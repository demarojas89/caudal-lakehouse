"""UI web de DuckDB (http://localhost:4213) con el lakehouse adjunto como `lake`.

No se corre directo: lo lanza `scripts/dev/duckdb_ui.sh`, con DuckDB 1.5.6 en un entorno aparte.
La interfaz que se baja de ui.duckdb.org no funciona con DuckDB 2.0.1 (la versión del proyecto):
falla con "RangeError: Offset is outside the bounds of the DataView".

Las claves de S3 llegan como AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY y DuckDB las toma con
`provider credential_chain`: no se escriben en ningún archivo.
"""

from __future__ import annotations

import os
import socket
import sys
import time

import duckdb

PUERTO_UI = 4213  # puerto fijo de la extensión `ui` de DuckDB


def puerto_ocupado(puerto: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", puerto)) == 0


def main() -> None:
    if puerto_ocupado(PUERTO_UI):
        sys.exit(
            f"ya hay un servidor en el puerto {PUERTO_UI} (¿otra UI abierta?). "
            "Cerralo con Ctrl-C antes de abrir otra: dos a la vez rompen la UI."
        )
    endpoint = os.environ["S3_ENDPOINT"]
    con = duckdb.connect()
    con.execute("install httpfs; load httpfs; install iceberg; load iceberg;")
    con.execute(
        "create secret s3 (type s3, provider credential_chain, chain 'env', region ?, "
        "endpoint ?, use_ssl ?, url_style 'path')",
        [os.environ["S3_REGION"], endpoint.split("://", 1)[1], endpoint.startswith("https://")],
    )
    con.execute(
        f"attach '{os.environ['ICEBERG_WAREHOUSE']}' as lake (type iceberg, "
        f"endpoint '{os.environ['ICEBERG_CATALOG_URI']}', authorization_type none, "
        "access_delegation_mode none)"
    )
    [(mensaje,)] = con.sql("call start_ui_server()").fetchall()
    print(
        f"DuckDB {duckdb.__version__}: {mensaje} El catálogo está adjunto como `lake`. "
        "Ctrl-C para terminar.",
        flush=True,
    )
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
