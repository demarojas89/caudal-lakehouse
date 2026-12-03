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


def source_dags(pipelines_dir: Path) -> list[SourceDag]:
    """Un DAG por source de `pipelines_dir/sources/*.yaml`, ordenados por nombre."""
    vistos: dict[str, Path] = {}
    dags: list[SourceDag] = []
    for archivo in sorted((pipelines_dir / "sources").glob("*.yaml")):
        try:
            doc = yaml.safe_load(archivo.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            raise PlanError(f"{archivo.name}: YAML inválido: {e}") from None
        if not isinstance(doc, dict) or doc.get("kind") != "source":
            continue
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
