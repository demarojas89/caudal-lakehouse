import pyarrow as pa
import pytest

from ducto.errors import SchemaContractError
from ducto.io.bronze import BronzeWriter

pytestmark = pytest.mark.integration

META = {"_source": "s", "_batch_id": "b1", "_file": "f.csv"}


def leer(catalog, table: str) -> pa.Table:
    return catalog.load_table(table).scan().to_arrow()


def test_escribe_con_columnas_de_metadata(catalog, test_ns):
    t = f"{test_ns}.t"
    n = BronzeWriter(catalog).write(t, [pa.record_batch({"a": ["1", "2"]})], META, "evolve")
    data = leer(catalog, t)
    assert n == 2
    assert set(data.column_names) == {"a", "_source", "_batch_id", "_file", "_ingested_at"}
    assert data.column("_file").to_pylist() == ["f.csv", "f.csv"]
    ingested = data.schema.field("_ingested_at").type
    assert pa.types.is_timestamp(ingested) and ingested.unit == "us" and ingested.tz is not None


def test_append_acumula(catalog, test_ns):
    t = f"{test_ns}.t"
    w = BronzeWriter(catalog)
    w.write(t, [pa.record_batch({"a": ["1", "2"]})], META, "evolve")
    w.write(t, [pa.record_batch({"a": ["1", "2"]})], {**META, "_batch_id": "b2"}, "evolve")
    assert leer(catalog, t).num_rows == 4


def test_varios_chunks_en_una_llamada(catalog, test_ns):
    t = f"{test_ns}.t"
    batches = [pa.record_batch({"a": [str(i)]}) for i in range(5)]
    assert BronzeWriter(catalog, chunk_rows=2).write(t, batches, META, "evolve") == 5
    assert sorted(leer(catalog, t).column("a").to_pylist()) == ["0", "1", "2", "3", "4"]


def test_falla_a_mitad_no_deja_filas(catalog, test_ns):
    t = f"{test_ns}.t"

    def lotes():
        yield pa.record_batch({"a": ["1"]})
        yield pa.record_batch({"a": ["2"]})
        raise RuntimeError("corte")

    w = BronzeWriter(catalog, chunk_rows=1)
    w.write(t, [pa.record_batch({"a": ["0"]})], META, "evolve")
    with pytest.raises(RuntimeError):
        w.write(t, lotes(), META, "evolve")
    assert leer(catalog, t).num_rows == 1


def test_evolve_agrega_columna_en_iceberg(catalog, test_ns):
    t = f"{test_ns}.t"
    w = BronzeWriter(catalog)
    w.write(t, [pa.record_batch({"a": ["1"]})], META, "evolve")
    w.write(t, [pa.record_batch({"a": ["2"], "b": ["x"]})], META, "evolve")
    rows = sorted(leer(catalog, t).select(["a", "b"]).to_pylist(), key=lambda r: r["a"])
    assert rows == [{"a": "1", "b": None}, {"a": "2", "b": "x"}]


def test_columna_faltante_queda_null(catalog, test_ns):
    t = f"{test_ns}.t"
    w = BronzeWriter(catalog)
    w.write(t, [pa.record_batch({"a": ["1"], "b": ["x"]})], META, "evolve")
    w.write(t, [pa.record_batch({"a": ["2"]})], META, "evolve")
    rows = sorted(leer(catalog, t).select(["a", "b"]).to_pylist(), key=lambda r: r["a"])
    assert rows == [{"a": "1", "b": "x"}, {"a": "2", "b": None}]


def test_freeze_falla_sin_escribir(catalog, test_ns):
    t = f"{test_ns}.t"
    w = BronzeWriter(catalog)
    w.write(t, [pa.record_batch({"a": ["1"]})], META, "freeze")
    with pytest.raises(SchemaContractError):
        w.write(t, [pa.record_batch({"a": ["2"], "b": ["x"]})], META, "freeze")
    assert leer(catalog, t).num_rows == 1
    assert "b" not in leer(catalog, t).column_names


def test_discard_descarta_columnas_nuevas(catalog, test_ns):
    t = f"{test_ns}.t"
    w = BronzeWriter(catalog)
    w.write(t, [pa.record_batch({"a": ["1"]})], META, "discard_new_columns")
    w.write(t, [pa.record_batch({"a": ["2"], "b": ["x"]})], META, "discard_new_columns")
    assert "b" not in leer(catalog, t).column_names
    assert leer(catalog, t).num_rows == 2


def test_texto_no_ascii_ida_y_vuelta(catalog, test_ns):
    t = f"{test_ns}.t"
    valores = ["Añelo", "Neuquén", "ÑANDÚ S.A."]
    BronzeWriter(catalog).write(t, [pa.record_batch({"a": valores})], META, "evolve")
    assert sorted(leer(catalog, t).column("a").to_pylist()) == sorted(valores)


def test_nulls_se_conservan(catalog, test_ns):
    t = f"{test_ns}.t"
    batch = pa.record_batch({"a": ["1", "2"], "gas": ["3.5", None]})
    BronzeWriter(catalog).write(t, [batch], META, "evolve")
    assert sorted(leer(catalog, t).column("gas").to_pylist(), key=str) == ["3.5", None]


def test_sin_filas_no_crea_la_tabla(catalog, test_ns):
    assert BronzeWriter(catalog).write(f"{test_ns}.t", [], META, "evolve") == 0
    assert catalog.list_tables(test_ns) == []
