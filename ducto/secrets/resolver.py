"""Resolución de `${secret:NOMBRE}`: variables de entorno en local, Secrets Manager en la nube."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Protocol

from ducto.errors import ConfigError


class SecretResolver(Protocol):
    def get(self, name: str) -> str: ...


class EnvSecretResolver:
    """Lee los secretos de variables de entorno (proveedor `env`)."""

    def __init__(self, environ: Mapping[str, str] | None = None):
        self._environ = os.environ if environ is None else environ

    def get(self, name: str) -> str:
        value = self._environ.get(name)
        if not value:
            raise ConfigError(f"falta el secreto {name} (proveedor env: variable de entorno)")
        return value


def get_resolver(provider: str, environ: Mapping[str, str] | None = None) -> SecretResolver:
    if provider == "env":
        return EnvSecretResolver(environ)
    if provider == "aws_secrets_manager":
        raise ConfigError(
            "el proveedor de secretos aws_secrets_manager se implementa en la fase de nube"
        )
    raise ConfigError(f"proveedor de secretos desconocido: {provider}")
