import pyarrow as pa
import pyarrow.compute as pc
import pytest

from ducto.config import load_profile
from ducto.engine import run_source
from ducto.spec import load_project
from ducto.state.store import StateStore
from tests.integration.conftest import FIXTURES, _drop_namespace, _new_namespace, subir
from tests.integration.dbt import run_dbt

pytestmark = pytest.mark.integration

SILVER = "produccion_pozo_mensual"


@pytest.fixture
def silver_ns(catalog):
    ns = _new_namespace(catalog)
    yield ns
    _drop_namespace(catalog, ns)


@pytest.fixture
def pipeline(test_project, test_ns, silver_ns, catalog):
    dbt_vars = {
        "bronze_schema": test_ns,
        "bronze_produccion": "produccion",
        "silver_schema": silver_ns,
    }

    def ingest():
        r = run_source(load_project(test_project), load_profile(test_project, "local"), "prod_test")
        assert r.status == "success", r.error
        return r

    def transform():
        run_dbt("run", "--select", SILVER, vars=dbt_vars)

    def silver() -> pa.Table:
        return catalog.load_table(f"{silver_ns}.{SILVER}").scan().to_arrow()

    def bronze() -> pa.Table:
        return catalog.load_table(f"{test_ns}.produccion").scan().to_arrow()

    return ingest, transform, silver, bronze


def claves(t: pa.Table) -> set:
    return {
        (r["idpozo"], r["anio"], r["mes"]) for r in t.select(["idpozo", "anio", "mes"]).to_pylist()
    }


def valor(t: pa.Table, idpozo: int, anio: int, mes: int, col: str):
    mask = pc.and_(
        pc.and_(pc.equal(t["idpozo"], idpozo), pc.equal(t["anio"], anio)), pc.equal(t["mes"], mes)
    )
    return t.filter(mask).column(col).to_pylist()


def test_silver_una_fila_por_pozo_mes(pipeline, store, drop_prefix):
    ingest, transform, silver, _ = pipeline
    subir(store, drop_prefix, "produccion-2021.csv")
    subir(store, drop_prefix, "produccion-2022.csv")
    ingest()
    transform()
    s = silver()
    assert s.num_rows == 7
    assert len(claves(s)) == 7


def test_republicacion_rectifica_sin_duplicar(pipeline, store, drop_prefix):
    ingest, transform, silver, _ = pipeline
    subir(store, drop_prefix, "produccion-2021.csv")
    subir(store, drop_prefix, "produccion-2022.csv")
    ingest()
    transform()
    assert valor(silver(), 145604, 2021, 1, "prod_pet") == [1200.5]
    original = (FIXTURES / "produccion-2021.csv").read_bytes()
    subir(store, drop_prefix, "produccion-2021.csv", original.replace(b"1200.5", b"1250.0"))
    assert ingest().units == 1
    transform()
    s = silver()
    assert s.num_rows == 7
    assert valor(s, 145604, 2021, 1, "prod_pet") == [1250.0]


def test_reejecutar_todo_no_duplica(pipeline, store, drop_prefix):
    ingest, transform, silver, _ = pipeline
    subir(store, drop_prefix, "produccion-2021.csv")
    ingest()
    transform()
    primera = silver().drop_columns(["_ingested_at"]).sort_by("idpozo")
    ingest()
    transform()
    assert silver().drop_columns(["_ingested_at"]).sort_by("idpozo") == primera


def test_estado_perdido_duplica_bronze_pero_no_silver(
    pipeline, store, drop_prefix, catalog, test_ns
):
    ingest, transform, silver, bronze = pipeline
    subir(store, drop_prefix, "produccion-2021.csv")
    ingest()
    transform()
    StateStore(catalog, test_ns).reset("prod_test", "test")
    ingest()
    transform()
    assert bronze().num_rows == 8
    assert silver().num_rows == 4


def test_silver_conserva_nulos(pipeline, store, drop_prefix):
    ingest, transform, silver, _ = pipeline
    subir(store, drop_prefix, "produccion-2021.csv")
    ingest()
    transform()
    assert valor(silver(), 145615, 2021, 1, "prod_gas") == [None]


def test_silver_tipa_columnas(pipeline, store, drop_prefix):
    ingest, transform, silver, _ = pipeline
    subir(store, drop_prefix, "produccion-2021.csv")
    ingest()
    transform()
    schema = silver().schema
    assert schema.field("idpozo").type == pa.int64()
    assert schema.field("anio").type == pa.int32()
    assert schema.field("prod_pet").type == pa.float64()
    assert schema.field("fecha_data").type == pa.date32()
    assert "COMPAÑÍA AÑELO S.A." in silver().column("empresa").to_pylist()


def test_dbt_parse_sin_vars_usa_los_namespaces_reales():
    from dbt.cli.main import dbtRunner

    from tests.integration.dbt import TRANSFORM

    args = ["parse", "--project-dir", str(TRANSFORM), "--profiles-dir", str(TRANSFORM)]
    result = dbtRunner().invoke(args)
    assert result.success, result.exception
    nodes = result.result.nodes.values()
    [modelo] = [n for n in nodes if n.name == SILVER]
    assert modelo.schema == "silver"
