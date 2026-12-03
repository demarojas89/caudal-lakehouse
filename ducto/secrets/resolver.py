"""Resolución de `${secret:NOMBRE}`: variables de entorno en local, Secrets Manager en la nube."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any, Protocol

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


class AwsSecretsManagerResolver:
    """Lee los secretos de AWS Secrets Manager (proveedor `aws_secrets_manager`).

    `${secret:NOMBRE}` busca `<DUCTO_SECRETS_PREFIX>NOMBRE` en la región `AWS_REGION`, con
    la credential chain del worker. El valor es el `SecretString` en texto plano. Cada
    secreto se pide una sola vez por proceso.
    """

    PREFIX_ENV_VAR = "DUCTO_SECRETS_PREFIX"

    def __init__(self, environ: Mapping[str, str] | None = None, client: Any = None):
        self._environ = os.environ if environ is None else environ
        self._client = client
        self._cache: dict[str, str] = {}

    def _get_client(self) -> Any:
        if self._client is None:
            region = self._environ.get("AWS_REGION")
            if not region:
                raise ConfigError(
                    "falta la variable de entorno AWS_REGION (proveedor aws_secrets_manager)"
                )
            import botocore.session

            self._client = botocore.session.get_session().create_client(
                "secretsmanager", region_name=region
            )
        return self._client

    def get(self, name: str) -> str:
        if name in self._cache:
            return self._cache[name]
        secret_id = self._environ.get(self.PREFIX_ENV_VAR, "") + name
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            response = self._get_client().get_secret_value(SecretId=secret_id)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "error")
            raise ConfigError(f"no se pudo leer el secreto {secret_id} ({code})") from None
        except BotoCoreError as e:
            raise ConfigError(f"no se pudo leer el secreto {secret_id}: {e}") from None
        value = response.get("SecretString")
        if value == "":
            raise ConfigError(f"el secreto {secret_id} está vacío")
        if value is None:
            raise ConfigError(f"el secreto {secret_id} tiene que ser texto (SecretString)")
        self._cache[name] = value
        return value


def get_resolver(
    provider: str, environ: Mapping[str, str] | None = None, *, client: Any = None
) -> SecretResolver:
    if provider == "env":
        return EnvSecretResolver(environ)
    if provider == "aws_secrets_manager":
        return AwsSecretsManagerResolver(environ, client)
    raise ConfigError(f"proveedor de secretos desconocido: {provider}")
