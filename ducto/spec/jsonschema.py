"""JSON Schema de los YAML de `pipelines/`, para autocompletar en el editor y validar en CI."""

from __future__ import annotations

from typing import Any, Union

from pydantic import TypeAdapter

from ducto.spec.models import CONNECTION_TYPES, SINK_TYPES, SOURCE_TYPES

SCHEMA_PATH = "schemas/ducto.schema.json"


def build_json_schema() -> dict[str, Any]:
    models = [*CONNECTION_TYPES.values(), *SOURCE_TYPES.values(), *SINK_TYPES.values()]
    schema = TypeAdapter(Union[tuple(models)]).json_schema()  # noqa: UP007
    schema["oneOf"] = schema.pop("anyOf")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "ducto: connection | source | sink",
        **schema,
    }
