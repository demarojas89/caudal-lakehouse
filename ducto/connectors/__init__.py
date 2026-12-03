"""Registro de conectores: cada `type` de source es una clase registrada una sola vez."""

from __future__ import annotations

from collections.abc import Callable

from ducto.connectors.base import ExtractUnit, RunContext, SourceConnector
from ducto.errors import SpecError

_REGISTRY: dict[str, type] = {}


def register(type_name: str) -> Callable[[type], type]:
    def decorator(cls: type) -> type:
        _REGISTRY[type_name] = cls
        return cls

    return decorator


def get_connector(type_name: str) -> SourceConnector:
    _load_builtin()
    cls = _REGISTRY.get(type_name)
    if cls is None:
        raise SpecError([f"no hay conector registrado para el tipo {type_name!r}"])
    return cls()


def _load_builtin() -> None:
    from ducto.connectors import file, rest_api  # noqa: F401  (se registran al importarse)


__all__ = ["ExtractUnit", "RunContext", "SourceConnector", "get_connector", "register"]
