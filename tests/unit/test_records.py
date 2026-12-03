import json

import pyarrow as pa
import pytest

from ducto.errors import SourceError
from ducto.io.records import extract_records, records_to_batch


def test_records_path_simple():
    assert extract_records(b'{"data": [{"a": 1}, {"a": 2}]}', "$.data[*]") == [{"a": 1}, {"a": 2}]


def test_records_path_anidado_bcra():
    body = json.dumps(
        {"results": [{"idVariable": 5, "detalle": [{"fecha": "2024-01-05", "valor": 812.25}]}]}
    ).encode()
    assert extract_records(body, "$.results[0].detalle[*]") == [
        {"fecha": "2024-01-05", "valor": 812.25}
    ]


def test_records_path_sin_match_da_cero():
    assert extract_records(b'{"otra": []}', "$.data[*]") == []


def test_match_que_no_es_objeto_falla():
    with pytest.raises(SourceError, match="objeto"):
        extract_records(b'{"data": [1, 2]}', "$.data[*]")


def test_json_invalido_falla():
    with pytest.raises(SourceError, match="JSON"):
        extract_records(b"<html>", "$.data[*]")


def test_records_to_batch_texto_y_json():
    b = records_to_batch(
        [
            {
                "fecha": "2024-01-05",
                "valor": 1617.5855,
                "ok": True,
                "n": None,
                "tags": ["a", "ñ"],
                "obj": {"b": 1, "a": "Neuquén"},
            }
        ]
    )
    assert b.schema.types == [pa.string()] * 6
    assert b.to_pylist() == [
        {
            "fecha": "2024-01-05",
            "valor": "1617.5855",
            "ok": "true",
            "n": None,
            "tags": '["a", "ñ"]',
            "obj": '{"a": "Neuquén", "b": 1}',
        }
    ]


def test_records_to_batch_claves_distintas_entre_registros():
    b = records_to_batch([{"a": 1}, {"b": 2, "a": 3}])
    assert b.schema.names == ["a", "b"]
    assert b.to_pylist() == [{"a": "1", "b": None}, {"a": "3", "b": "2"}]


def test_records_to_batch_vacio():
    assert records_to_batch([]).num_rows == 0
