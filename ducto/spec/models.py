"""Modelos Pydantic de los recursos declarativos de `pipelines/`."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Literal

from jsonpath_ng import parse as jsonpath_parse
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
TableName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class S3Connection(_Model):
    """Bucket (y prefijo opcional) en S3/MinIO. Las credenciales salen del perfil."""

    kind: Literal["connection"]
    name: Name
    type: Literal["s3"]
    bucket: str
    prefix: str = ""


class CsvOptions(_Model):
    delimiter: str = Field(",", min_length=1, max_length=1)
    encoding: str = "utf-8"
    header: bool = True
    column_names: list[str] | None = None
    quote_char: str = Field('"', min_length=1, max_length=1)

    @model_validator(mode="after")
    def _names_without_header(self) -> CsvOptions:
        if not self.header and not self.column_names:
            raise ValueError("con header: false hay que declarar column_names")
        return self


class Target(_Model):
    table: TableName

    @property
    def namespace(self) -> str:
        return self.table.split(".", 1)[0]

    @property
    def name(self) -> str:
        return self.table.split(".", 1)[1]


class FileSource(_Model):
    """Archivos CSV/JSON/JSONL de un bucket, por patrón glob."""

    kind: Literal["source"]
    name: Name
    type: Literal["file"]
    connection: Name
    pattern: str
    format: Literal["csv", "json", "jsonl"]
    csv: CsvOptions = CsvOptions()
    primary_key: list[str] = []
    schema_contract: Literal["evolve", "freeze", "discard_new_columns"] = "evolve"
    schedule: str | None = None
    target: Target


# --- rest_api -----------------------------------------------------------------------------

_SECRET_REF = re.compile(r"^\$\{secret:[A-Z][A-Z0-9_]*\}$")
TEMPLATE = re.compile(r"\{\{\s*([a-z_.]+)\s*\}\}")
TEMPLATE_VARS = {"incremental.start", "incremental.end", "run.date"}


def _secret_ref(value: str) -> str:
    if not _SECRET_REF.fullmatch(value):
        raise ValueError("el secreto tiene que ser ${secret:NOMBRE}, nunca un valor literal")
    return value


def _jsonpath(value: str) -> str:
    try:
        jsonpath_parse(value)
    except Exception as e:  # noqa: BLE001 — jsonpath-ng lanza varios tipos
        raise ValueError(f"JSONPath inválido: {e}") from e
    return value


SecretRef = Annotated[str, AfterValidator(_secret_ref)]
JsonPath = Annotated[str, AfterValidator(_jsonpath)]


class AuthNone(_Model):
    type: Literal["none"] = "none"


class AuthApiKey(_Model):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    type: Literal["api_key"]
    in_: Literal["header", "query"] = Field(alias="in")
    name: str
    value: SecretRef


class AuthBearer(_Model):
    type: Literal["bearer"]
    token: SecretRef


Auth = Annotated[AuthNone | AuthApiKey | AuthBearer, Field(discriminator="type")]


class RetryConfig(_Model):
    max_attempts: int = Field(5, ge=1)
    backoff_s: float = Field(1.0, ge=0)
    max_backoff_s: float = Field(60.0, ge=0)


class RateLimit(_Model):
    requests_per_second: float = Field(gt=0)


class RestConnection(_Model):
    """API REST: URL base, autenticación (secretos como ${secret:...}), reintentos y límites."""

    kind: Literal["connection"]
    name: Name
    type: Literal["rest_api"]
    base_url: str
    auth: Auth = AuthNone()
    headers: dict[str, str] = {}
    retry: RetryConfig = RetryConfig()
    rate_limit: RateLimit | None = None
    timeout_s: float = Field(60.0, gt=0)


class NoPagination(_Model):
    type: Literal["none"] = "none"


class OffsetPagination(_Model):
    type: Literal["offset"]
    offset_param: str
    limit_param: str
    page_size: int = Field(gt=0)


class PagePagination(_Model):
    type: Literal["page"]
    page_param: str
    page_size_param: str | None = None
    page_size: int = Field(gt=0)
    start_page: int = 1


class CursorPagination(_Model):
    type: Literal["cursor"]
    cursor_param: str | None = None
    cursor_path: JsonPath | None = None
    link_header: bool = False

    @model_validator(mode="after")
    def _one_mode(self) -> CursorPagination:
        by_body = self.cursor_param is not None and self.cursor_path is not None
        if by_body == self.link_header:
            raise ValueError(
                "cursor: declarar cursor_path + cursor_param (cursor en el cuerpo) "
                "o link_header: true (header Link), uno de los dos"
            )
        return self


Pagination = Annotated[
    NoPagination | OffsetPagination | PagePagination | CursorPagination,
    Field(discriminator="type"),
]


class Incremental(_Model):
    field: str
    initial: date
    lookback: Annotated[str, StringConstraints(pattern=r"^\d+d$")] = "0d"


class RestRequest(_Model):
    path: str
    params: dict[str, str] = {}


class RestSource(_Model):
    """Registros de una API REST (GET), paginados, con carga incremental opcional."""

    kind: Literal["source"]
    name: Name
    type: Literal["rest_api"]
    connection: Name
    request: RestRequest
    pagination: Pagination = NoPagination()
    records_path: JsonPath
    incremental: Incremental | None = None
    primary_key: list[str] = []
    schema_contract: Literal["evolve", "freeze", "discard_new_columns"] = "evolve"
    schedule: str | None = None
    target: Target

    @model_validator(mode="after")
    def _templates(self) -> RestSource:
        used = {m for v in self.request.params.values() for m in TEMPLATE.findall(v)}
        unknown = used - TEMPLATE_VARS
        if unknown:
            raise ValueError(
                f"plantilla desconocida: {', '.join(sorted(unknown))}; "
                f"disponibles: {', '.join(sorted(TEMPLATE_VARS))}"
            )
        if any(u.startswith("incremental.") for u in used) and self.incremental is None:
            raise ValueError("las plantillas {{ incremental.* }} requieren declarar incremental")
        return self


# --- sinks ---------------------------------------------------------------------------------


class FilterAll(_Model):
    """Publica el modelo entero."""

    type: Literal["all"] = "all"


class FilterLatest(_Model):
    """Publica solo el último período con datos: las filas con `max(field)`."""

    type: Literal["latest"]
    field: str


SinkFilter = Annotated[FilterAll | FilterLatest, Field(discriminator="type")]


class _SinkBase(_Model):
    kind: Literal["sink"]
    name: Name
    connection: Name
    model: TableName
    filter: SinkFilter = FilterAll()
    # Assets que disparan el sink (siempre por Assets, nunca por cron). Vacío: el modelo.
    depends_on: list[TableName] = []

    @property
    def triggers(self) -> list[str]:
        return list(self.depends_on) or [self.model]


class SinkRequest(_Model):
    method: Literal["POST", "PUT"] = "POST"
    path: str
    params: dict[str, str] = {}


class RestSink(_SinkBase):
    """Publica un modelo gold en una API REST, en lotes, con dead letter."""

    type: Literal["rest_api"]
    request: SinkRequest
    batch_size: int = Field(500, gt=0)
    records_key: str | None = None  # None: el cuerpo es un arreglo JSON
    fields: dict[str, str] | None = None  # {campo_destino: columna_origen}


class FileSink(_SinkBase):
    """Escribe un modelo gold como Parquet o CSV en un bucket, particionado por fecha de corrida."""

    type: Literal["file"]
    format: Literal["parquet", "csv"] = "parquet"


# Un tipo nuevo se registra acá.
CONNECTION_TYPES: dict[str, type[_Model]] = {"s3": S3Connection, "rest_api": RestConnection}
SOURCE_TYPES: dict[str, type[_Model]] = {"file": FileSource, "rest_api": RestSource}
SINK_TYPES: dict[str, type[_Model]] = {"rest_api": RestSink, "file": FileSink}

Connection = S3Connection | RestConnection
Source = FileSource | RestSource
Sink = RestSink | FileSink
