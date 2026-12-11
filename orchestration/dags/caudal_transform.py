"""dbt (silver → gold) con Cosmos, disparado por cualquier Asset de bronze.

Al terminar, `publicar_gold` emite un Asset `gold.<modelo>` por cada modelo gold que Cosmos
renderizó (respeta `CAUDAL_DBT_EXCLUDE`, p. ej. `tag:eia+` sin clave de la EIA). Hoy ningún DAG
los consume: documentan el linaje hasta gold.
"""

from __future__ import annotations

import operator
import os
from datetime import UTC, datetime
from functools import reduce
from pathlib import Path

from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.sdk import DAG, Asset
from cosmos import DbtTaskGroup, ExecutionConfig, ProfileConfig, ProjectConfig, RenderConfig
from cosmos.constants import LoadMode
from include.caudal_orq.plan import source_dags

CAUDAL_VENV = os.environ["CAUDAL_VENV"]
CAUDAL_PROJECT_DIR = Path(os.environ["CAUDAL_PROJECT_DIR"])
TRANSFORM_DIR = CAUDAL_PROJECT_DIR / "transform"
EXCLUDE = os.environ.get("CAUDAL_DBT_EXCLUDE", "").split()
# Cada tarea dbt abre su DuckDB con hasta DBT_DUCKDB_MEMORY_LIMIT: en paralelo agotan la memoria.
MAX_TASKS = int(os.environ.get("CAUDAL_DBT_MAX_TASKS", "1"))

bronze = [Asset(name=s.asset) for s in source_dags(CAUDAL_PROJECT_DIR / "pipelines")]

with DAG(
    dag_id="caudal_transform",
    schedule=reduce(operator.or_, bronze) if bronze else None,
    start_date=datetime(2026, 1, 1, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=MAX_TASKS,
    tags=["dbt", "transform"],
    doc_md="dbt build de silver y gold sobre Iceberg; se dispara con cualquier bronze nuevo.",
):
    dbt = DbtTaskGroup(
        group_id="dbt",
        project_config=ProjectConfig(TRANSFORM_DIR),
        profile_config=ProfileConfig(
            profile_name="caudal",
            target_name="local",
            profiles_yml_filepath=TRANSFORM_DIR / "profiles.yml",
        ),
        execution_config=ExecutionConfig(dbt_executable_path=f"{CAUDAL_VENV}/bin/dbt"),
        render_config=RenderConfig(
            load_method=LoadMode.DBT_LS, exclude=EXCLUDE, emit_datasets=False
        ),
        operator_args={"install_deps": False},
    )

    modelos_gold = sorted(
        node.name
        for node in dbt.dbt_graph.filtered_nodes.values()
        if node.resource_type.value == "model" and "gold" in Path(node.file_path).parts
    )
    publicar_gold = EmptyOperator(
        task_id="publicar_gold", outlets=[Asset(name=f"gold.{m}") for m in modelos_gold]
    )
    dbt >> publicar_gold
