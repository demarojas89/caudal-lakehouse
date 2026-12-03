"""Carga y validación de `pipelines/`: junta todos los problemas en un solo SpecError."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ducto.errors import SpecError
from ducto.secrets import check_placeholders
from ducto.spec.models import (
    CONNECTION_TYPES,
    SINK_TYPES,
    SOURCE_TYPES,
    Connection,
    Sink,
    Source,
)

PIPELINES_DIR = "pipelines"
# carpeta → (kind esperado, tipos disponibles)
_FOLDERS = {
    "connections": ("connection", CONNECTION_TYPES),
    "sources": ("source", SOURCE_TYPES),
    "sinks": ("sink", SINK_TYPES),
}
# tipo de recurso → tipo de conexión que necesita
_CONNECTION_FOR = {"file": "s3", "rest_api": "rest_api"}


@dataclass
class Project:
    root: Path
    connections: dict[str, Connection] = field(default_factory=dict)
    sources: dict[str, Source] = field(default_factory=dict)
    sinks: dict[str, Sink] = field(default_factory=dict)


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _loc(err: dict) -> str:
    return ".".join(str(x) for x in err["loc"]) or "(raíz)"


def load_project(project_dir: Path) -> Project:
    root = Path(project_dir)
    project = Project(root=root)
    problems: list[str] = []
    invalid_names: set[str] = set()  # recursos con nombre pero inválidos: no se re-reportan
    seen: dict[tuple[str, str], str] = {}

    for folder, (kind, types) in _FOLDERS.items():
        for path in sorted((root / PIPELINES_DIR / folder).glob("*.yaml")):
            rel = path.relative_to(root).as_posix()
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
            except yaml.YAMLError as e:
                problems.append(f"{rel}: YAML inválido: {e}")
                continue
            if not isinstance(data, dict):
                problems.append(f"{rel}: se espera un mapeo YAML")
                continue
            name = data.get("name")
            if data.get("kind") != kind:
                problems.append(f"{rel}: kind: se espera {kind!r} en {folder}/")
                continue
            placeholder_problems = [p for s in _strings(data) for p in check_placeholders(s)]
            problems += [f"{rel}: {p}" for p in placeholder_problems]
            model = types.get(data.get("type"))
            if model is None:
                problems.append(
                    f"{rel}: type: {data.get('type')!r} no existe; "
                    f"disponibles: {', '.join(sorted(types))}"
                )
                invalid_names.add(str(name))
                continue
            try:
                resource = model.model_validate(data)
            except ValidationError as e:
                problems += [f"{rel}: {_loc(err)}: {err['msg']}" for err in e.errors()]
                invalid_names.add(str(name))
                continue
            if placeholder_problems:
                continue
            if (kind, resource.name) in seen:
                problems.append(
                    f"{rel}: name: {resource.name!r} duplicado "
                    f"(ya está en {seen[kind, resource.name]})"
                )
                continue
            seen[kind, resource.name] = rel
            target = {
                "connection": project.connections,
                "source": project.sources,
                "sink": project.sinks,
            }[kind]
            target[resource.name] = resource

    for kind, resources in (("source", project.sources), ("sink", project.sinks)):
        for name, res in resources.items():
            if res.connection in invalid_names:
                continue
            conn = project.connections.get(res.connection)
            rel = seen[kind, name]
            needed = _CONNECTION_FOR[res.type]
            if conn is None:
                problems.append(f"{rel}: connection: no existe la conexión {res.connection!r}")
            elif conn.type != needed:
                problems.append(
                    f"{rel}: connection: un {kind} {res.type} necesita una conexión {needed}"
                )

    if problems:
        raise SpecError(problems)
    return project
