from pathlib import Path

import pytest

from poc.bronze import append_csv

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
LOTE1 = FIXTURES / "produccion_lote1.csv"


@pytest.mark.integration
def test_bronze_append_acumula(catalog):
    assert append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1") == 4
    assert append_csv(catalog, "bronze.poc_produccion", LOTE1, "b2") == 4
    t = catalog.load_table("bronze.poc_produccion").scan().to_arrow()
    assert t.num_rows == 8
    assert set(t["_batch_id"].to_pylist()) == {"b1", "b2"}


@pytest.mark.integration
def test_bronze_preserva_texto_no_ascii(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1")
    t = catalog.load_table("bronze.poc_produccion").scan().to_arrow()
    assert "Compañía Neuquina Ñandú" in t["empresa"].to_pylist()


@pytest.mark.integration
def test_bronze_admite_timestamps_del_csv(catalog):
    # pyarrow infiere timestamp[ns]; Iceberg v2 solo admite microsegundos.
    con_fechas = FIXTURES / "produccion_con_fechas.csv"
    assert append_csv(catalog, "bronze.poc_produccion", con_fechas, "b1") == 2
    t = catalog.load_table("bronze.poc_produccion").scan().to_arrow()
    assert str(t["fechaingreso"][0].as_py()) == "2021-02-19 09:03:42.791525"
