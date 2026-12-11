"""Gold sobre Iceberg real (MinIO + Lakekeeper): build completo y rectificación."""

import pyarrow.compute as pc
import pytest

from ducto.config import load_profile
from ducto.engine import run_source
from ducto.spec import load_project
from tests.integration.conftest import FIXTURES, _drop_namespace, _new_namespace, subir
from tests.integration.dbt import run_dbt

pytestmark = pytest.mark.integration


@pytest.fixture
def namespaces(catalog):
    silver, gold = _new_namespace(catalog), _new_namespace(catalog)
    yield silver, gold
    _drop_namespace(catalog, gold)
    _drop_namespace(catalog, silver)


@pytest.fixture
def pipeline(test_project, test_ns, namespaces, catalog):
    silver_ns, gold_ns = namespaces
    dbt_vars = {
        "bronze_schema": test_ns,
        "bronze_produccion": "produccion",
        "silver_schema": silver_ns,
        "gold_schema": gold_ns,
    }

    def ingest():
        r = run_source(load_project(test_project), load_profile(test_project, "local"), "prod_test")
        assert r.status == "success", r.error

    def build():
        # El namespace de prueba solo tiene producción: fuera la EIA, el BCRA y el clima.
        return run_dbt(
            "build",
            "--select",
            "+gold",
            "--exclude",
            "tag:eia+",
            "cotizaciones_diarias",
            "clima_renovables_diario+",
            vars=dbt_vars,
        )

    def gold(tabla: str):
        return catalog.load_table(f"{gold_ns}.{tabla}").scan().to_arrow()

    return ingest, build, gold


def petroleo(t, idpozo: int, mes: str):
    mask = pc.and_(pc.equal(t["idpozo"], idpozo), pc.equal(pc.cast(t["mes"], "string"), mes))
    return t.filter(mask).column("petroleo_m3").to_pylist()


def test_gold_refleja_rectificacion(pipeline, store, drop_prefix):
    ingest, build, gold = pipeline
    subir(store, drop_prefix, "produccion-2021.csv")
    subir(store, drop_prefix, "produccion-2022.csv")
    ingest()
    build()
    fct = gold("fct_produccion_mensual")
    assert fct.num_rows == 7
    assert petroleo(fct, 145604, "2021-01-01") == [1200.5]

    original = (FIXTURES / "produccion-2021.csv").read_bytes()
    subir(store, drop_prefix, "produccion-2021.csv", original.replace(b"1200.5", b"1250.0"))
    ingest()
    build()
    fct = gold("fct_produccion_mensual")
    assert fct.num_rows == 7
    assert petroleo(fct, 145604, "2021-01-01") == [1250.0]
    operadora = gold("mart_produccion_operadora")
    assert operadora.num_rows == 7
