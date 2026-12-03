"""Consola SQL sobre el lakehouse local: DuckDB con el catálogo Iceberg adjunto como `lake`.

Uso (desde la raíz del repo, con las variables de .env):
    set -a && . ./.env && set +a
    uv run python -m scripts.dev.consultar "select * from lake.silver.cotizaciones_diarias limit 5"
    uv run python -m scripts.dev.consultar          # sin argumentos: modo interactivo
    uv run python -m scripts.dev.consultar --ui     # UI web de DuckDB en http://localhost:4213

La UI corre en este proceso (las consultas se ejecutan en WSL, con estas credenciales); los
archivos de la interfaz los baja de ui.duckdb.org la primera vez.
"""

from __future__ import annotations

import os
import sys
import time

import duckdb


def conectar() -> duckdb.DuckDBPyConnection:
    endpoint = os.environ["S3_ENDPOINT"]
    con = duckdb.connect()
    con.execute("install httpfs; load httpfs; install iceberg; load iceberg;")
    con.execute(
        "create secret s3 (type s3, key_id ?, secret ?, region ?, endpoint ?, use_ssl ?, "
        "url_style 'path')",
        [
            os.environ["S3_ACCESS_KEY"],
            os.environ["S3_SECRET_KEY"],
            os.environ["S3_REGION"],
            endpoint.split("://", 1)[1],
            endpoint.startswith("https://"),
        ],
    )
    con.execute(
        f"attach '{os.environ['ICEBERG_WAREHOUSE']}' as lake (type iceberg, "
        f"endpoint '{os.environ['ICEBERG_CATALOG_URI']}', authorization_type none, "
        "access_delegation_mode none)"
    )
    return con


def main() -> None:
    con = conectar()
    if sys.argv[1:] == ["--ui"]:
        [(mensaje,)] = con.sql("call start_ui_server()").fetchall()
        print(f"{mensaje} El catálogo está adjunto como `lake`. Ctrl-C para terminar.", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return
    if len(sys.argv) > 1:
        con.sql(" ".join(sys.argv[1:])).show(max_rows=50)
        return
    print("Catálogo adjunto como `lake`. Terminá cada consulta con `;`. Ctrl-D para salir.")
    buffer = ""
    while True:
        try:
            linea = input("lake> " if not buffer else "  ... ")
        except EOFError:
            print()
            return
        buffer += linea + "\n"
        if buffer.strip().endswith(";"):
            try:
                con.sql(buffer).show(max_rows=50)
            except duckdb.Error as e:
                print(f"error: {e}")
            buffer = ""


if __name__ == "__main__":
    main()
