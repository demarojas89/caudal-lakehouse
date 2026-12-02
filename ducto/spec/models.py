"""Modelos Pydantic de los recursos declarativos de `pipelines/`."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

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


# Un tipo nuevo se registra acá (la Fase 3 agrega `rest_api`).
CONNECTION_TYPES: dict[str, type[_Model]] = {"s3": S3Connection}
SOURCE_TYPES: dict[str, type[_Model]] = {"file": FileSource}

Connection = S3Connection
Source = FileSource
