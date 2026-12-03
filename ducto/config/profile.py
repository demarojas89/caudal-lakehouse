"""Perfiles por entorno (`profiles/<nombre>.yaml`): toda la configuración que cambia entre
local y nube vive acá, fuera del código."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from ducto.errors import ConfigError
from ducto.secrets import get_resolver, interpolate

DEFAULT_PROFILE = "local"
PROFILE_ENV_VAR = "DUCTO_PROFILE"
PROFILES_DIR = "profiles"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StorageConfig(_Model):
    endpoint: str | None = None
    region: str
    access_key: str | None = None
    secret_key: str | None = None
    path_style: bool = False
    landing_bucket: str

    @model_validator(mode="after")
    def _keys_together(self) -> StorageConfig:
        if (self.access_key is None) != (self.secret_key is None):
            raise ValueError("access_key y secret_key van los dos o ninguno")
        return self


class CatalogConfig(_Model):
    uri: str
    warehouse: str
    meta_namespace: str = "ducto_meta"
    auth: Literal["none", "sigv4"] = "none"
    # Servicio con el que se firma (SigV4): Glue Data Catalog o S3 Tables.
    signing_name: Literal["glue", "s3tables"] = "glue"


class SecretsConfig(_Model):
    provider: Literal["env", "aws_secrets_manager"]


class Profile(_Model):
    name: str
    secrets: SecretsConfig
    storage: StorageConfig
    catalog: CatalogConfig

    @model_validator(mode="after")
    def _sigv4_sin_endpoint(self) -> Profile:
        # Con SigV4 PyIceberg y DuckDB usan los endpoints de AWS de la región: un endpoint
        # S3 propio (MinIO, VPC endpoint) se ignoraría en silencio.
        if self.catalog.auth == "sigv4" and self.storage.endpoint:
            raise ValueError("con catalog.auth sigv4 no se admite storage.endpoint")
        return self


def _read_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ConfigError(f"{path.name}: YAML inválido: {e}") from e


def _validate(data: Any, path: Path) -> Profile:
    try:
        return Profile.model_validate(data)
    except ValidationError as e:
        problems = "; ".join(
            f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()
        )
        raise ConfigError(f"perfil {path.name} inválido: {problems}") from e


def parse_profile(path: Path) -> Profile:
    """Valida un perfil sin resolver sus placeholders."""
    return _validate(_read_yaml(path), path)


def _resolve(value: Any, fn) -> Any:
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, dict):
        return {k: _resolve(v, fn) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, fn) for v in value]
    return value


def load_profile(
    project_dir: Path, name: str | None = None, environ: Mapping[str, str] | None = None
) -> Profile:
    """Carga `<project_dir>/profiles/<nombre>.yaml` y resuelve `${env:}` y `${secret:}`.

    El nombre sale de `name`, de `DUCTO_PROFILE` o es `local`.
    """
    env = os.environ if environ is None else environ
    name = name or env.get(PROFILE_ENV_VAR) or DEFAULT_PROFILE
    profiles_dir = Path(project_dir) / PROFILES_DIR
    path = profiles_dir / f"{name}.yaml"
    if not path.is_file():
        available = sorted(p.stem for p in profiles_dir.glob("*.yaml"))
        raise ConfigError(
            f"no existe el perfil {name!r}; disponibles: {', '.join(available) or 'ninguno'}"
        )
    raw = parse_profile(path)
    resolver = get_resolver(raw.secrets.provider, env)
    data = _resolve(
        raw.model_dump(exclude_none=True),
        lambda s: interpolate(s, secrets=resolver, environ=env),
    )
    return _validate(data, path)
