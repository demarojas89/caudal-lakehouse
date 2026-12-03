"""Qué DAGs generar a partir de `pipelines/`. Solo usa PyYAML: corre en el entorno de Airflow,
donde `ducto` no está instalado (vive en su propio venv). La validación completa de los YAML
es `ducto validate`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


class PlanError(Exception):
    """Un YAML de `pipelines/` no permite armar el DAG. El mensaje nombra el archivo."""


@dataclass(frozen=True)
class SourceDag:
    dag_id: str
    source: str
    schedule: str | None
    asset: str  # nombre del Asset de Airflow: la tabla bronze (`bronze.<tabla>`)


@dataclass(frozen=True)
class SinkDag:
    dag_id: str
    sink: str
    assets: tuple[str, ...]  # Assets gold que lo disparan (todos: AND)


def _docs(pipelines_dir: Path, folder: str, kind: str):
    """(archivo, documento) de cada YAML de `folder` con el `kind` esperado."""
    for archivo in sorted((pipelines_dir / folder).glob("*.yaml")):
        try:
            doc = yaml.safe_load(archivo.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            raise PlanError(f"{archivo.name}: YAML inválido: {e}") from None
        if isinstance(doc, dict) and doc.get("kind") == kind:
            yield archivo, doc


def sink_dags(pipelines_dir: Path) -> list[SinkDag]:
    """Un DAG por sink de `pipelines_dir/sinks/*.yaml`, ordenados por nombre."""
    vistos: dict[str, Path] = {}
    dags: list[SinkDag] = []
    for archivo, doc in _docs(pipelines_dir, "sinks", "sink"):
        name, model = doc.get("name"), doc.get("model")
        if not isinstance(name, str) or not name:
            raise PlanError(f"{archivo.name}: falta `name`")
        if not isinstance(model, str) or not model:
            raise PlanError(f"{archivo.name}: falta `model`")
        if name in vistos:
            raise PlanError(
                f"{archivo.name}: el sink {name!r} ya está definido en {vistos[name].name}"
            )
        vistos[name] = archivo
        depends_on = doc.get("depends_on") or [model]
        dags.append(SinkDag(dag_id=f"ducto__sink__{name}", sink=name, assets=tuple(depends_on)))
    return sorted(dags, key=lambda d: d.sink)


def source_dags(pipelines_dir: Path) -> list[SourceDag]:
    """Un DAG por source de `pipelines_dir/sources/*.yaml`, ordenados por nombre."""
    vistos: dict[str, Path] = {}
    dags: list[SourceDag] = []
    for archivo, doc in _docs(pipelines_dir, "sources", "source"):
        name = doc.get("name")
        table = (
            (doc.get("target") or {}).get("table") if isinstance(doc.get("target"), dict) else None
        )
        if not isinstance(name, str) or not name:
            raise PlanError(f"{archivo.name}: falta `name`")
        if not isinstance(table, str) or not table:
            raise PlanError(f"{archivo.name}: falta `target.table`")
        if name in vistos:
            raise PlanError(
                f"{archivo.name}: el source {name!r} ya está definido en {vistos[name].name}"
            )
        vistos[name] = archivo
        dags.append(
            SourceDag(
                dag_id=f"ducto__source__{name}",
                source=name,
                schedule=doc.get("schedule"),
                asset=table,
            )
        )
    return sorted(dags, key=lambda d: d.source)
