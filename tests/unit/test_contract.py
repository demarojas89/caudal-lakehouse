import pyarrow as pa
import pytest

from ducto.errors import SchemaContractError
from ducto.io.contract import apply_plan, normalize_schema, reconcile


def S(**cols) -> pa.Schema:
    return pa.schema(list(cols.items()))


def test_sin_tabla_usa_el_esquema_entrante():
    p = reconcile(None, S(a=pa.string()), "freeze")
    assert p.target == S(a=pa.string()) and p.added == [] and p.dropped == []


def test_mismo_esquema_no_cambia_nada():
    p = reconcile(S(a=pa.string()), S(a=pa.string()), "freeze")
    assert p.added == [] and p.dropped == []


def test_evolve_agrega_columnas():
    p = reconcile(S(a=pa.string()), S(a=pa.string(), b=pa.string()), "evolve")
    assert p.added == ["b"]
    assert p.target.names == ["a", "b"]


def test_freeze_falla_columna_nueva():
    with pytest.raises(SchemaContractError, match="b"):
        reconcile(S(a=pa.string()), S(a=pa.string(), b=pa.string()), "freeze")


def test_freeze_falla_columna_faltante():
    with pytest.raises(SchemaContractError, match="b"):
        reconcile(S(a=pa.string(), b=pa.string()), S(a=pa.string()), "freeze")


def test_discard_descarta_columnas_nuevas():
    p = reconcile(S(a=pa.string()), S(a=pa.string(), b=pa.string()), "discard_new_columns")
    assert p.dropped == ["b"] and p.added == [] and p.target.names == ["a"]


@pytest.mark.parametrize("contract", ["evolve", "freeze", "discard_new_columns"])
def test_cambio_de_tipo_incompatible_siempre_falla(contract):
    with pytest.raises(SchemaContractError, match="columna a"):
        reconcile(S(a=pa.int64()), S(a=pa.string()), contract)


def test_ensanchamiento_int32_a_int64_ok():
    p = reconcile(S(a=pa.int64()), S(a=pa.int32()), "freeze")
    b = apply_plan(pa.record_batch({"a": pa.array([1], pa.int32())}), p)
    assert b.schema.field("a").type == pa.int64()


def test_float32_a_float64_ok():
    reconcile(S(a=pa.float64()), S(a=pa.float32()), "freeze")


def test_angostar_int64_a_int32_falla():
    with pytest.raises(SchemaContractError):
        reconcile(S(a=pa.int32()), S(a=pa.int64()), "evolve")


def test_columna_faltante_se_completa_con_null():
    p = reconcile(S(a=pa.string(), b=pa.string()), S(a=pa.string()), "evolve")
    b = apply_plan(pa.record_batch({"a": ["1"]}), p)
    assert b.schema.names == ["a", "b"]
    assert b.column(1).to_pylist() == [None]


def test_apply_plan_descarta_y_ordena():
    p = reconcile(
        S(a=pa.string(), b=pa.string()),
        S(b=pa.string(), a=pa.string(), c=pa.string()),
        "discard_new_columns",
    )
    b = apply_plan(pa.record_batch({"b": ["2"], "a": ["1"], "c": ["3"]}), p)
    assert b.schema.names == ["a", "b"]
    assert b.to_pylist() == [{"a": "1", "b": "2"}]


def test_normaliza_ns_null_y_large_string():
    n = normalize_schema(S(t=pa.timestamp("ns", tz="UTC"), x=pa.null(), s=pa.large_string()))
    assert n.types == [pa.timestamp("us", tz="UTC"), pa.string(), pa.string()]
