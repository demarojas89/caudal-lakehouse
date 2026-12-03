"""Registro de sinks: cada `type` de sink es una clase registrada una sola vez."""

from __future__ import annotations

from collections.abc import Callable

from ducto.errors import SpecError
from ducto.sinks.base import PublishResult, SinkConnector, SinkContext

_REGISTRY: dict[str, type] = {}


def register(type_name: str) -> Callable[[type], type]:
    def decorator(cls: type) -> type:
        _REGISTRY[type_name] = cls
        return cls

    return decorator


def get_sink(type_name: str) -> SinkConnector:
    _load_builtin()
    cls = _REGISTRY.get(type_name)
    if cls is None:
        raise SpecError([f"no hay sink registrado para el tipo {type_name!r}"])
    return cls()


def _load_builtin() -> None:
    from ducto.sinks import file, rest_api  # noqa: F401  (se registran al importarse)


__all__ = ["PublishResult", "SinkConnector", "SinkContext", "get_sink", "register"]
