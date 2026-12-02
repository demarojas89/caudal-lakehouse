import io

import pyarrow as pa
import pytest

from ducto.errors import SourceError
from ducto.io.readers import read_batches
from ducto.spec import FileSource


def src(fmt: str = "csv", **csv_opts) -> FileSource:
    return FileSource.model_validate(
        {
            "kind": "source",
            "name": "s",
            "type": "file",
            "connection": "c",
            "pattern": "*",
            "format": fmt,
            "csv": csv_opts,
            "target": {"table": "bronze.t"},
        }
    )


def leer(data: bytes, fmt: str = "csv", **kw) -> pa.Table:
    batches = list(read_batches(io.BytesIO(data), src(fmt, **kw)))
    return pa.Table.from_batches(batches)


def test_csv_todas_las_columnas_como_texto():
    t = leer(b"idpozo,prod_pet,fecha\n1,10.5,2021-01-31\n")
    assert t.schema.types == [pa.string(), pa.string(), pa.string()]
    assert t.column("idpozo").to_pylist() == ["1"]
    assert t.column("prod_pet").to_pylist() == ["10.5"]


def test_csv_vacios_son_null():
    assert leer(b"a,b\n1,\n").column("b").to_pylist() == [None]


def test_csv_con_bom():
    assert leer("﻿idpozo,x\n1,2\n".encode()).column_names == ["idpozo", "x"]


def test_csv_latin1_y_no_ascii():
    t = leer("empresa\nCompañía Añelo\n".encode("latin-1"), encoding="latin-1")
    assert t.column("empresa").to_pylist() == ["Compañía Añelo"]


def test_csv_utf8_no_ascii():
    t = leer("empresa,yac\nÑANDÚ S.A.,Neuquén\n".encode())
    assert t.to_pylist() == [{"empresa": "ÑANDÚ S.A.", "yac": "Neuquén"}]


def test_csv_punto_y_coma():
    assert leer(b"a;b\n1;2\n", delimiter=";").column_names == ["a", "b"]


def test_csv_comillas_con_delimitador_adentro():
    assert leer(b'a,b\n"x,y",2\n').column("a").to_pylist() == ["x,y"]


def test_csv_sin_header_usa_column_names():
    t = leer(b"1,2\n", header=False, column_names=["x", "y"])
    assert t.column("y").to_pylist() == ["2"]


def test_csv_en_lotes():
    batches = list(read_batches(io.BytesIO(b"a\n" + b"1\n" * 5), src(), chunk_rows=2))
    assert [b.num_rows for b in batches] == [2, 2, 1]


def test_csv_solo_header_no_da_filas():
    assert sum(b.num_rows for b in read_batches(io.BytesIO(b"a,b\n"), src())) == 0


def test_csv_fila_malformada_falla():
    with pytest.raises(SourceError):
        leer(b"a,b\n1,2\n3,4,5\n")


def test_jsonl():
    t = leer(b'{"a": 1, "b": "x"}\n{"a": 2, "b": "y"}\n', "jsonl")
    assert t.num_rows == 2
    assert t.schema.field("a").type == pa.int64()


def test_json_array():
    assert leer(b'[{"a": 1}, {"a": 2}]', "json").column("a").to_pylist() == [1, 2]


def test_json_array_en_lotes():
    data = b"[" + b",".join(b'{"a": 1}' for _ in range(5)) + b"]"
    batches = list(read_batches(io.BytesIO(data), src("json"), chunk_rows=2))
    assert [b.num_rows for b in batches] == [2, 2, 1]


def test_json_raiz_no_array_falla():
    with pytest.raises(SourceError, match="array"):
        leer(b'{"a": 1}', "json")


def test_jsonl_malformado_falla_con_source_error():
    with pytest.raises(SourceError):
        leer(b'{"a": 1}\n{"a": \n', "jsonl")
