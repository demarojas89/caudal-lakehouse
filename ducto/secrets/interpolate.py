"""Interpolación de `${env:NOMBRE}` y `${secret:NOMBRE}` en strings de configuración."""

from __future__ import annotations

import re
from collections.abc import Mapping

from ducto.errors import ConfigError
from ducto.secrets.resolver import SecretResolver

PLACEHOLDER = re.compile(r"\$\{(env|secret):([A-Z][A-Z0-9_]*)\}")
_ANY_PLACEHOLDER = re.compile(r"\$\{[^}]*\}?")


def interpolate(value: str, *, secrets: SecretResolver, environ: Mapping[str, str]) -> str:
    """Reemplaza los placeholders. Una variable o secreto faltante lanza ConfigError."""

    def _replace(match: re.Match[str]) -> str:
        kind, name = match.groups()
        if kind == "secret":
            return secrets.get(name)
        resolved = environ.get(name)
        if not resolved:
            raise ConfigError(f"falta la variable de entorno {name}")
        return resolved

    return PLACEHOLDER.sub(_replace, value)


def check_placeholders(value: str) -> list[str]:
    """Un problema por cada `${...}` que no sea `${env:NOMBRE}` o `${secret:NOMBRE}`."""
    return [
        f"placeholder inválido {m.group(0)!r} (se espera ${{env:NOMBRE}} o ${{secret:NOMBRE}})"
        for m in _ANY_PLACEHOLDER.finditer(value)
        if not PLACEHOLDER.fullmatch(m.group(0))
    ]
