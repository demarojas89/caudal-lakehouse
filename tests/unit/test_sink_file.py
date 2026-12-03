import io
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from ducto.sinks import get_sink
from ducto.sinks.base import SinkContext
from ducto.sinks.file import FileSink as FileSinkImpl
from ducto.sinks.file import export_key
from ducto.spec import FileSink, Project, S3Connection


class FakeStore:
    """ObjectStore en memoria: guarda lo escrito al cerrar el archivo."""

    def __init__(self):
        self.objects: dict[tuple[str, str], bytes] = {}

    def open_write(self, bucket, key):
        store = self

        class _W(io.BytesIO):
            def close(self):
                if not self.closed:
                    store.objects[bucket, key] = self.getvalue()
                super().close()

            def discard(self):  # como fsspec: descarta sin publicar el objeto
                super().close()

        return _W()


def spec(fmt="parquet") -> FileSink:
    return FileSink.model_validate(
        {
            "kind": "sink",
            "name": "export",
            "type": "file",
            "connection": "exports",
            "model": "gold.fct",
            "format": fmt,
        }
    )


def publicar(s, batches, prefix="valorizacion/"):
    store = FakeStore()
    conn = S3Connection(
        kind="connection", name="exports", type="s3", bucket="exports", prefix=prefix
    )
    ctx = SinkContext(
        run_id="R1",
        run_date=date(2026, 12, 3),
        project=Project(root=Path("."), connections={"exports": conn}),
        profile=None,
        store=store,
    )
    return FileSinkImpl().publish(s, batches, ctx), store


TABLA = pa.table({"mes": [date(2023, 12, 1)] * 3, "valor": [1.0, 2.0, 3.5]})


def test_registro():
    assert isinstance(get_sink("file"), FileSinkImpl)


def test_export_key():
    assert export_key("valorizacion/", date(2026, 12, 3), "x", "parquet") == (
        "valorizacion/2026-12-03/x.parquet"
    )
    assert export_key("valorizacion", date(2026, 12, 3), "x", "csv") == (
        "valorizacion/2026-12-03/x.csv"
    )
    assert export_key("", date(2026, 1, 2), "x", "csv") == "2026-01-02/x.csv"


def test_escribe_parquet_legible():
    r, store = publicar(spec(), TABLA.to_batches(max_chunksize=2))
    assert (r.rows, r.units, r.failed) == (3, 1, [])
    data = store.objects["exports", "valorizacion/2026-12-03/export.parquet"]
    assert pq.read_table(io.BytesIO(data)).equals(TABLA)


def test_escribe_csv_con_encabezado():
    r, store = publicar(spec("csv"), TABLA.to_batches())
    data = store.objects["exports", "valorizacion/2026-12-03/export.csv"]
    assert data.decode().splitlines()[0] == '"mes","valor"'
    assert pacsv.read_csv(io.BytesIO(data)).num_rows == 3


def test_sin_filas_no_escribe():
    r, store = publicar(spec(), [])
    assert (r.rows, r.units) == (0, 0)
    assert store.objects == {}


def test_falla_a_mitad_no_deja_archivo_parcial():
    import pytest

    def lotes():
        yield TABLA.to_batches()[0]
        raise RuntimeError("se cortó la lectura")

    store = FakeStore()
    conn = S3Connection(kind="connection", name="exports", type="s3", bucket="exports")
    ctx = SinkContext(
        run_id="R1",
        run_date=date(2026, 12, 3),
        project=Project(root=Path("."), connections={"exports": conn}),
        profile=None,
        store=store,
    )
    with pytest.raises(RuntimeError):
        FileSinkImpl().publish(spec(), lotes(), ctx)
    assert store.objects == {}
