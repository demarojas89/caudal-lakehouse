"""Un DAG por sink de `pipelines/sinks/*.yaml`.

Cada DAG se dispara por los Assets gold de su sink (`depends_on`, o el modelo; si son varios,
espera a todos) y corre `ducto run sink`. Nunca por cron (spec 7.3). Si gold no cambió desde
la última publicación, la tarea queda `skipped`.
"""

from __future__ import annotations

import operator
import os
from datetime import UTC, datetime, timedelta
from functools import reduce
from pathlib import Path

from airflow.sdk import DAG, Asset, task
from airflow.sdk.exceptions import AirflowSkipException
from include.caudal_orq.ducto_task import SinDatosNuevos, correr_sink
from include.caudal_orq.plan import SinkDag, sink_dags

CAUDAL_VENV = os.environ["CAUDAL_VENV"]
CAUDAL_PROJECT_DIR = os.environ["CAUDAL_PROJECT_DIR"]
# Con max_active_runs=1, un envío colgado bloquearía el sink.
PUBLISH_TIMEOUT = timedelta(minutes=int(os.environ.get("CAUDAL_SINK_TIMEOUT_MIN", "30")))


def _sink_dag(spec: SinkDag) -> DAG:
    with DAG(
        dag_id=spec.dag_id,
        schedule=reduce(operator.and_, [Asset(name=a) for a in spec.assets]),
        start_date=datetime(2026, 1, 1, tzinfo=UTC),
        catchup=False,
        max_active_runs=1,
        tags=["ducto", "sink"],
        doc_md=f"Publica el sink `{spec.sink}` con `ducto` cuando se actualiza "
        + ", ".join(f"`{a}`" for a in spec.assets)
        + ".",
    ) as dag:

        @task(execution_timeout=PUBLISH_TIMEOUT)
        def publish() -> dict:
            try:
                return correr_sink(
                    spec.sink,
                    ducto_bin=f"{CAUDAL_VENV}/bin/ducto",
                    project_dir=CAUDAL_PROJECT_DIR,
                )
            except SinDatosNuevos as e:
                raise AirflowSkipException(str(e)) from None

        publish()
    return dag


for _spec in sink_dags(Path(CAUDAL_PROJECT_DIR) / "pipelines"):
    globals()[_spec.dag_id] = _sink_dag(_spec)
