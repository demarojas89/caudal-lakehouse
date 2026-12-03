"""Lógica de orquestación que no necesita Airflow (orchestration/include/caudal_orq)."""

import json
import subprocess
from pathlib import Path

import pytest
from include.caudal_orq.ducto_task import (
    DuctoFallo,
    SinDatosNuevos,
    comando_sink,
    comando_source,
    correr_sink,
    correr_source,
)
from include.caudal_orq.plan import PlanError, SinkDag, SourceDag, sink_dags, source_dags

REPO = Path(__file__).resolve().parents[2]


def _yaml(dir_: Path, archivo: str, name: str, table: str, schedule: str | None = None):
    (dir_ / "sources").mkdir(parents=True, exist_ok=True)
    extra = f'schedule: "{schedule}"\n' if schedule else ""
    (dir_ / "sources" / archivo).write_text(
        f"kind: source\nname: {name}\ntype: file\n{extra}target: {{ table: {table} }}\n"
    )


def test_source_dags_del_repo():
    dags = source_dags(REPO / "pipelines")
    assert len(dags) == len(list((REPO / "pipelines" / "sources").glob("*.yaml")))
    assert (
        SourceDag(
            dag_id="ducto__source__energia_produccion_pozos",
            source="energia_produccion_pozos",
            schedule="0 6 * * *",
            asset="bronze.energia__produccion_pozos",
        )
        in dags
    )


def test_agregar_un_yaml_agrega_un_dag(tmp_path):
    _yaml(tmp_path, "a.yaml", "a", "bronze.a", "0 1 * * *")
    assert [d.dag_id for d in source_dags(tmp_path)] == ["ducto__source__a"]
    _yaml(tmp_path, "b.yaml", "b", "bronze.b")
    assert [d.dag_id for d in source_dags(tmp_path)] == ["ducto__source__a", "ducto__source__b"]


def test_source_sin_schedule_queda_manual(tmp_path):
    _yaml(tmp_path, "a.yaml", "a", "bronze.a")
    assert source_dags(tmp_path)[0].schedule is None


def test_yaml_invalido_nombra_el_archivo(tmp_path):
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "roto.yaml").write_text("kind: source\nname: [sin cerrar\n")
    with pytest.raises(PlanError, match="roto.yaml"):
        source_dags(tmp_path)


def test_source_sin_target_nombra_el_archivo(tmp_path):
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "x.yaml").write_text("kind: source\nname: x\n")
    with pytest.raises(PlanError, match="x.yaml"):
        source_dags(tmp_path)


def test_nombre_repetido_falla(tmp_path):
    _yaml(tmp_path, "uno.yaml", "a", "bronze.a")
    _yaml(tmp_path, "dos.yaml", "a", "bronze.b")
    with pytest.raises(PlanError, match=r"dos\.yaml.*uno\.yaml|uno\.yaml.*dos\.yaml"):
        source_dags(tmp_path)


class FakeRunner:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.result = (returncode, stdout, stderr)
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        rc, out, err = self.result
        return subprocess.CompletedProcess(cmd, rc, out, err)


def _json(**kw):
    base = {"name": "s", "run_id": "r1", "status": "success", "rows": 5, "units": 1, "error": None}
    return json.dumps({**base, **kw})


def test_correr_source_devuelve_el_resultado():
    runner = FakeRunner(stdout="aviso de pyiceberg\n" + _json(rows=5) + "\n")
    r = correr_source("s", ducto_bin="bin/ducto", project_dir="proj", runner=runner)
    assert r["rows"] == 5 and r["run_id"] == "r1"


def test_sin_filas_nuevas_no_publica():
    runner = FakeRunner(stdout=_json(rows=0, units=0))
    with pytest.raises(SinDatosNuevos):
        correr_source("s", ducto_bin="bin/ducto", project_dir="proj", runner=runner)


def test_falla_de_ducto_levanta_error_con_el_mensaje():
    runner = FakeRunner(returncode=1, stdout=_json(status="failed", rows=0, error="HTTP 403"))
    with pytest.raises(DuctoFallo, match="HTTP 403"):
        correr_source("s", ducto_bin="bin/ducto", project_dir="proj", runner=runner)
    runner = FakeRunner(returncode=1, stderr="error: no se pudo conectar al catálogo\n")
    with pytest.raises(DuctoFallo, match="no se pudo conectar al catálogo"):
        correr_source("s", ducto_bin="bin/ducto", project_dir="proj", runner=runner)


def test_el_comando_no_lleva_secretos():
    assert comando_source("bin/ducto", "proj", "s") == [
        "bin/ducto",
        "run",
        "source",
        "s",
        "--json",
        "--project-dir",
        "proj",
    ]
    runner = FakeRunner(stdout=_json())
    correr_source("s", ducto_bin="bin/ducto", project_dir="proj", runner=runner)
    [(cmd, kwargs)] = runner.calls
    assert cmd == comando_source("bin/ducto", "proj", "s")
    assert "env" not in kwargs  # los secretos viajan por el entorno heredado


def test_json_inesperado_con_exit_0_falla():
    # Un JSON que no es el resultado de ducto no puede tomarse como "sin datos" en silencio.
    for stdout in ['{"foo": 1}', _json(status="failed"), _json(rows="5")]:
        runner = FakeRunner(stdout=stdout)
        with pytest.raises(DuctoFallo, match="inesperad"):
            correr_source("s", ducto_bin="bin/ducto", project_dir="proj", runner=runner)


# --- sinks ------------------------------------------------------------------------------


def _sink(dir_: Path, archivo: str, texto: str):
    (dir_ / "sinks").mkdir(parents=True, exist_ok=True)
    (dir_ / "sinks" / archivo).write_text(texto)


def test_sink_dags_del_repo():
    assert sink_dags(REPO / "pipelines") == [
        SinkDag(
            dag_id="ducto__sink__export_valorizacion_partner",
            sink="export_valorizacion_partner",
            assets=("gold.fct_valorizacion_mensual",),
        ),
        SinkDag(
            dag_id="ducto__sink__reporte_mensual_operadoras",
            sink="reporte_mensual_operadoras",
            assets=("gold.mart_produccion_operadora",),
        ),
    ]


def test_sink_sin_depends_on_usa_el_modelo(tmp_path):
    _sink(tmp_path, "a.yaml", "kind: sink\nname: a\nmodel: gold.m\n")
    _sink(tmp_path, "b.yaml", "kind: sink\nname: b\nmodel: gold.m\ndepends_on: [gold.x, gold.y]\n")
    assert [d.assets for d in sink_dags(tmp_path)] == [("gold.m",), ("gold.x", "gold.y")]


def test_sin_carpeta_de_sinks_no_hay_dags(tmp_path):
    assert sink_dags(tmp_path) == []


def test_sink_yaml_sin_model_nombra_el_archivo(tmp_path):
    _sink(tmp_path, "x.yaml", "kind: sink\nname: x\n")
    with pytest.raises(PlanError, match="x.yaml"):
        sink_dags(tmp_path)


def test_sink_nombre_repetido_falla(tmp_path):
    _sink(tmp_path, "uno.yaml", "kind: sink\nname: a\nmodel: gold.m\n")
    _sink(tmp_path, "dos.yaml", "kind: sink\nname: a\nmodel: gold.m\n")
    with pytest.raises(PlanError, match="uno.yaml"):
        sink_dags(tmp_path)


def test_comando_sink():
    assert comando_sink("bin/ducto", "proj", "k") == [
        "bin/ducto",
        "run",
        "sink",
        "k",
        "--json",
        "--project-dir",
        "proj",
    ]


def test_correr_sink_publica():
    runner = FakeRunner(stdout=_json(rows=13, skipped=False))
    assert correr_sink("k", ducto_bin="b", project_dir="p", runner=runner)["rows"] == 13


def test_correr_sink_sin_cambios():
    runner = FakeRunner(stdout=_json(status="skipped", rows=0, skipped=True))
    with pytest.raises(SinDatosNuevos):
        correr_sink("k", ducto_bin="b", project_dir="p", runner=runner)


def test_correr_sink_vacio_no_es_skip():
    # Un modelo vacío publica 0 filas: la corrida terminó bien y no hay nada que saltear.
    runner = FakeRunner(stdout=_json(rows=0, units=0, skipped=False))
    assert correr_sink("k", ducto_bin="b", project_dir="p", runner=runner)["rows"] == 0


def test_correr_sink_falla():
    out = _json(status="failed", rows=1, error="1 lotes a dead letter: HTTP 503", skipped=False)
    with pytest.raises(DuctoFallo, match="dead letter"):
        correr_sink("k", ducto_bin="b", project_dir="p", runner=FakeRunner(1, out))
