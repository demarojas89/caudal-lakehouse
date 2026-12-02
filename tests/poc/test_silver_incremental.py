from pathlib import Path

import pytest

from poc.bronze import append_csv
from poc.dbt_runner import dbt

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
LOTE1 = FIXTURES / "produccion_lote1.csv"
LOTE2 = FIXTURES / "produccion_lote2.csv"


def run_silver() -> None:
    """Plan A: dbt escribe el incremental directo en el catálogo Iceberg."""
    dbt("run", "--select", "poc_produccion")


@pytest.mark.integration
def test_silver_aplica_rectificacion(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1")
    run_silver()
    append_csv(catalog, "bronze.poc_produccion", LOTE2, "b2")
    run_silver()
    t = catalog.load_table("silver.poc_produccion").scan().to_arrow().to_pylist()
    feb = [r for r in t if r["idpozo"] == 1001 and r["anio"] == 2024 and r["mes"] == 2]
    assert len(feb) == 1 and feb[0]["prod_pet"] == 130.0
    assert len(t) == 5


@pytest.mark.integration
def test_silver_idempotente_ante_lote_repetido(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1")
    run_silver()
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1-retry")
    run_silver()
    assert catalog.load_table("silver.poc_produccion").scan().to_arrow().num_rows == 4
