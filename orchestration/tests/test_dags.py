"""Integridad de los DAGs. Corre dentro del contenedor: `astro dev pytest --env ../.env`."""

from pathlib import Path

import pytest

DAGS = Path(__file__).resolve().parents[1] / "dags"
SOURCES = {
    "ducto__source__bcra_tipo_cambio_a3500": "bronze.bcra__tipo_cambio_a3500",
    "ducto__source__eia_brent_spot": "bronze.eia__brent_spot",
    "ducto__source__eia_henry_hub_spot": "bronze.eia__henry_hub_spot",
    "ducto__source__open_meteo_clima_diario": "bronze.open_meteo__clima_diario",
    "ducto__source__energia_produccion_pozos": "bronze.energia__produccion_pozos",
}


@pytest.fixture(scope="session")
def dagbag():
    # Cosmos guarda la caché de `dbt ls` en Variables: hace falta la base de metadata.
    from airflow.utils.db import initdb

    initdb()
    try:
        from airflow.dag_processing.dagbag import DagBag
    except ImportError:  # ubicación anterior
        from airflow.models import DagBag
    return DagBag(dag_folder=str(DAGS), include_examples=False)


def _outlet_names(task) -> list[str]:
    return sorted(o.name for o in task.outlets)


def test_sin_errores_de_import(dagbag):
    assert dagbag.import_errors == {}


def test_un_dag_por_source(dagbag):
    ids = {d for d in dagbag.dag_ids if d.startswith("ducto__source__")}
    assert ids == set(SOURCES)


def test_dags_de_source_no_se_pisan(dagbag):
    for dag_id in SOURCES:
        dag = dagbag.dags[dag_id]
        assert dag.max_active_runs == 1, dag_id
        assert dag.catchup is False, dag_id


def test_ingest_publica_el_asset_bronze(dagbag):
    for dag_id, asset in SOURCES.items():
        assert _outlet_names(dagbag.dags[dag_id].get_task("ingest")) == [asset]


def test_schedule_del_yaml(dagbag):
    dag = dagbag.dags["ducto__source__energia_produccion_pozos"]
    assert dag.timetable.expression == "0 6 * * *"


def _asset_names(cond) -> set[str]:
    """Nombres de los Assets de una condición (Asset, AssetAny o AssetAll anidados)."""
    if hasattr(cond, "objects"):
        return set().union(*(_asset_names(o) for o in cond.objects))
    return {cond.name}


def test_transform_se_dispara_por_bronze(dagbag):
    dag = dagbag.dags["caudal_transform"]
    assert _asset_names(dag.timetable.asset_condition) == set(SOURCES.values())
    assert dag.max_active_runs == 1


def test_transform_limita_las_tareas_dbt_en_paralelo(dagbag):
    # Cada tarea dbt abre su DuckDB con hasta DBT_DUCKDB_MEMORY_LIMIT (3 GB): seis a la vez
    # agotaron los 8 GB de WSL (swap lleno, token del api-server vencido, DNS sin respuesta).
    import os

    esperado = int(os.environ.get("CAUDAL_DBT_MAX_TASKS", "1"))
    assert dagbag.dags["caudal_transform"].max_active_tasks == esperado


def test_transform_publica_gold(dagbag):
    outlets = _outlet_names(dagbag.dags["caudal_transform"].get_task("publicar_gold"))
    assert "gold.fct_produccion_mensual" in outlets
    assert "gold.mart_produccion_operadora" in outlets


def test_transform_respeta_la_exclusion_de_la_eia(dagbag):
    import os

    if "tag:eia+" not in os.environ.get("CAUDAL_DBT_EXCLUDE", ""):
        pytest.skip("CAUDAL_DBT_EXCLUDE no excluye la EIA en este entorno")
    dag = dagbag.dags["caudal_transform"]
    assert "gold.fct_valorizacion_mensual" not in _outlet_names(dag.get_task("publicar_gold"))
    assert not [t for t in dag.task_ids if "fct_valorizacion_mensual" in t]


def test_ingest_tiene_timeout(dagbag):
    # Con max_active_runs=1, una corrida colgada bloquearía el source para siempre.
    for dag_id in SOURCES:
        assert dagbag.dags[dag_id].get_task("ingest").execution_timeout is not None, dag_id


SINKS = {
    "ducto__sink__reporte_mensual_operadoras": {"gold.mart_produccion_operadora"},
    "ducto__sink__export_valorizacion_partner": {"gold.fct_valorizacion_mensual"},
}


def test_un_dag_por_sink(dagbag):
    ids = {d for d in dagbag.dag_ids if d.startswith("ducto__sink__")}
    assert ids == set(SINKS)


def test_sink_se_dispara_por_gold(dagbag):
    for dag_id, assets in SINKS.items():
        dag = dagbag.dags[dag_id]
        assert _asset_names(dag.timetable.asset_condition) == assets, dag_id


def test_sink_no_se_pisa(dagbag):
    for dag_id in SINKS:
        dag = dagbag.dags[dag_id]
        assert dag.max_active_runs == 1, dag_id
        assert dag.catchup is False, dag_id
        publish = dag.get_task("publish")
        assert publish.execution_timeout is not None
        assert publish.outlets == []


def test_los_sinks_escuchan_assets_que_transform_publica(dagbag):
    # Un sink que espera un Asset que nadie emite no correría nunca (salvo los de la EIA,
    # excluidos en local).
    publicados = set(_outlet_names(dagbag.dags["caudal_transform"].get_task("publicar_gold")))
    assert SINKS["ducto__sink__reporte_mensual_operadoras"] <= publicados
