"""Lectura de gold con DuckDB, para los sinks.

El catálogo Iceberg se adjunta como `lake` (igual que en `transform/profiles.yml`), así el
filtro y la proyección corren en SQL y los lotes salen sin cargar el modelo entero en memoria.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import duckdb
import pyarrow as pa

from ducto.config import Profile
from ducto.errors import SourceError
from ducto.spec import FilterLatest, SinkFilter

CATALOG_ALIAS = "lake"


_ENDPOINT_TYPES = {"glue": "glue", "s3tables": "s3_tables"}


def lake_attach_sql(profile: Profile) -> tuple[list[str], list]:
    """Sentencias de DuckDB para adjuntar el catálogo del perfil como `lake`.

    Devuelve las sentencias y los parámetros de la que crea el secreto S3 (la segunda).
    Local: secreto con claves y endpoint, catálogo REST sin auth. AWS (`sigv4`): secreto con
    la credential chain y `endpoint_type` de Glue o S3 Tables (DuckDB firma solo).
    """
    storage = profile.storage
    catalog = profile.catalog
    if catalog.auth == "sigv4":
        return [
            "install httpfs; load httpfs; install iceberg; load iceberg; install aws; load aws;",
            "create secret ducto_s3 (type s3, provider credential_chain, region ?)",
            f"attach {_literal(catalog.warehouse)} as {CATALOG_ALIAS} (type iceberg, "
            f"endpoint_type {_ENDPOINT_TYPES[catalog.signing_name]}, secret ducto_s3)",
        ], [storage.region]
    secret = ["type s3", "region ?"]
    args: list = [storage.region]
    if storage.access_key and storage.secret_key:
        secret += ["key_id ?", "secret ?"]
        args += [storage.access_key, storage.secret_key]
    if storage.endpoint:
        scheme, _, host = storage.endpoint.partition("://")
        secret += ["endpoint ?", "use_ssl ?"]
        args += [host, scheme == "https"]
    if storage.path_style:
        secret.append("url_style 'path'")
    return [
        "install httpfs; load httpfs; install iceberg; load iceberg;",
        f"create secret ducto_s3 ({', '.join(secret)})",
        f"attach {_literal(catalog.warehouse)} as {CATALOG_ALIAS} (type iceberg, "
        f"endpoint {_literal(catalog.uri)}, authorization_type none, "
        "access_delegation_mode none)",
    ], args


def connect_lake(profile: Profile) -> duckdb.DuckDBPyConnection:
    """DuckDB con el catálogo Iceberg del perfil adjunto como `lake`."""
    statements, secret_args = lake_attach_sql(profile)
    con = duckdb.connect()
    try:
        con.execute(statements[0])
        con.execute(statements[1], secret_args)
        con.execute(statements[2])
    except duckdb.Error as e:
        con.close()
        raise SourceError(f"no se pudo adjuntar el catálogo en {profile.catalog.uri}: {e}") from e
    return con


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


@dataclass(frozen=True)
class Selection:
    """Lo que un sink va a publicar: la consulta, cuántas filas, su huella y el período."""

    sql: str
    rows: int
    fingerprint: str
    period: str | None


class GoldReader:
    def __init__(self, con: duckdb.DuckDBPyConnection, catalog_alias: str = CATALOG_ALIAS):
        self._con = con
        self._alias = catalog_alias

    def _columns(self, table: str, model: str) -> list[str]:
        try:
            cur = self._con.execute(f"select * from {table} limit 0")
        except duckdb.CatalogException:
            raise SourceError(f"no existe el modelo {model} en el catálogo") from None
        return [d[0] for d in cur.description]

    def select(
        self, model: str, filter: SinkFilter, fields: dict[str, str] | None = None
    ) -> Selection:
        ns, name = model.split(".", 1)
        table = f"{_ident(self._alias)}.{_ident(ns)}.{_ident(name)}"
        columns = self._columns(table, model)
        wanted = list((fields or {}).values())
        if isinstance(filter, FilterLatest):
            wanted.append(filter.field)
        missing = [c for c in wanted if c not in columns]
        if missing:
            raise SourceError(
                f"{model}: no existe la columna {missing[0]!r}; columnas: {', '.join(columns)}"
            )

        projection = (
            ", ".join(f"{_ident(src)} as {_ident(dst)}" for dst, src in fields.items())
            if fields
            else "*"
        )
        sql = f"select {projection} from {table}"
        period = None
        if isinstance(filter, FilterLatest):
            col = _ident(filter.field)
            (period,) = self._con.execute(f"select max({col})::varchar from {table}").fetchone()
            sql += f" where {col} = (select max({col}) from {table})"

        rows, digest = self._con.execute(
            f"select count(*), coalesce(sum(hash(t)::hugeint), 0) "
            f"from (select {self._normalized(sql)} from ({sql}) s) t"
        ).fetchone()
        return Selection(sql=sql, rows=rows, fingerprint=f"{rows}:{digest}", period=period)

    def _normalized(self, sql: str) -> str:
        """Columnas para la huella: FLOAT/DOUBLE a 12 cifras significativas. dbt reconstruye
        gold con sum() de dobles en un orden que cambia entre corridas, y los últimos bits
        (98.32 → 98.32000000000001) no son datos nuevos."""
        cur = self._con.execute(f"select * from ({sql}) s limit 0")
        cols = []
        for name, type_, *_ in cur.description:
            col = _ident(name)
            if str(type_) in ("DOUBLE", "FLOAT"):
                col = f"printf('%.12g', {col}) as {col}"
            cols.append(col)
        return ", ".join(cols)

    def batches(self, sel: Selection, size: int) -> Iterator[pa.RecordBatch]:
        """Lotes de exactamente `size` filas (el último, el resto)."""
        reader = self._con.cursor().sql(sel.sql).to_arrow_reader(size)
        pending: list[pa.RecordBatch] = []
        count = 0
        for batch in reader:
            if batch.num_rows == 0:
                continue
            pending.append(batch)
            count += batch.num_rows
            while count >= size:
                table = pa.Table.from_batches(pending)
                yield table.slice(0, size).combine_chunks().to_batches()[0]
                rest = table.slice(size)
                pending = rest.combine_chunks().to_batches() if rest.num_rows else []
                count = rest.num_rows
        if count:
            yield pa.Table.from_batches(pending).combine_chunks().to_batches()[0]
