from pathlib import Path

import pytest

from poc.bronze import append_csv
from poc.dbt_runner import dbt

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
LOTE1 = FIXTURES / "produccion_lote1.csv"


@pytest.mark.integration
def test_dbt_lee_bronze_y_escribe_silver_iceberg(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1")
    dbt("run", "--select", "poc_produccion_full")
    # Leído con PyIceberg: prueba interoperabilidad entre motores.
    t = catalog.load_table("silver.poc_produccion_full").scan().to_arrow()
    assert t.num_rows == 4


@pytest.mark.integration
def test_silver_conserva_nulos(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1")
    dbt("run", "--select", "poc_produccion_full")
    rows = (
        catalog.load_table("silver.poc_produccion_full")
        .scan(row_filter="idpozo == 1002 and mes == 1")
        .to_arrow()
        .to_pylist()
    )
    assert len(rows) == 1
    assert rows[0]["prod_gas"] is None


@pytest.mark.integration
def test_iceberg_table_reejecutar_reemplaza_sin_duplicar(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1")
    dbt("run", "--select", "poc_produccion_full")
    dbt("run", "--select", "poc_produccion_full")
    table = catalog.load_table("silver.poc_produccion_full")
    assert table.scan().to_arrow().num_rows == 4
    # El reemplazo es un snapshot nuevo sobre la misma tabla (queda historial).
    assert len(table.snapshots()) >= 2
