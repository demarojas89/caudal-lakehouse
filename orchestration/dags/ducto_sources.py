"""Un DAG por source de `pipelines/sources/*.yaml`.

Cada DAG corre `ducto run source` (en su propio venv) y publica el Asset de su tabla bronze.
Si la corrida no trae filas nuevas, la tarea queda `skipped` y no hay evento del Asset: dbt
no se dispara de gusto.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from airflow.sdk import DAG, Asset, task
from airflow.sdk.exceptions import AirflowSkipException
from include.caudal_orq.ducto_task import SinDatosNuevos, correr_source
from include.caudal_orq.plan import SourceDag, source_dags

CAUDAL_VENV = os.environ["CAUDAL_VENV"]
CAUDAL_PROJECT_DIR = os.environ["CAUDAL_PROJECT_DIR"]
# Tope por corrida: con max_active_runs=1, una ingesta colgada bloquearía el source.
INGEST_TIMEOUT = timedelta(minutes=int(os.environ.get("CAUDAL_INGEST_TIMEOUT_MIN", "60")))


def _source_dag(spec: SourceDag) -> DAG:
    with DAG(
        dag_id=spec.dag_id,
        schedule=spec.schedule,
        start_date=datetime(2026, 1, 1, tzinfo=UTC),
        catchup=False,
        max_active_runs=1,
        tags=["ducto", "source"],
        doc_md=f"Ingesta del source `{spec.source}` a `{spec.asset}` con `ducto`.",
    ) as dag:

        @task(outlets=[Asset(name=spec.asset)], execution_timeout=INGEST_TIMEOUT)
        def ingest() -> dict:
            try:
                return correr_source(
                    spec.source,
                    ducto_bin=f"{CAUDAL_VENV}/bin/ducto",
                    project_dir=CAUDAL_PROJECT_DIR,
                )
            except SinDatosNuevos as e:
                raise AirflowSkipException(str(e)) from None

        ingest()
    return dag


for _spec in source_dags(Path(CAUDAL_PROJECT_DIR) / "pipelines"):
    globals()[_spec.dag_id] = _source_dag(_spec)
