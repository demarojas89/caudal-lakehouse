"""Medición de la PoC con datos reales (Task 5, Step 5). Evidencia para dimensionar, sin umbral.

Cada fase corre en su propio proceso, para medir la memoria pico por separado:

    /usr/bin/time -v uv run python -m poc.medicion preparar <csv_original> <csv_preparado>
    /usr/bin/time -v uv run python -m poc.medicion bronze <csv_preparado>
    /usr/bin/time -v uv run python -m poc.medicion silver
    /usr/bin/time -v uv run python -m poc.medicion relote <csv_preparado>   # mismo año otra vez
    /usr/bin/time -v uv run python -m poc.medicion silver                   # merge incremental

`preparar` solo renombra `areayacimiento` → `yacimiento` (nombre que usa el modelo de la PoC)
y conserva todas las columnas, para que bronze tenga el ancho real del dataset.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from pyarrow import csv
from pyiceberg.exceptions import NoSuchTableError

from poc.bronze import append_csv
from poc.dbt_runner import dbt
from poc.settings import Settings, load_catalog

BRONZE = "bronze.poc_produccion"
SILVER = "silver.poc_produccion"


def preparar(origen: Path, destino: Path) -> None:
    tabla = csv.read_csv(origen)
    nombres = ["yacimiento" if n == "areayacimiento" else n for n in tabla.column_names]
    csv.write_csv(tabla.rename_columns(nombres), destino)
    print(f"preparado: {tabla.num_rows} filas, {tabla.num_columns} columnas -> {destino}")


def bronze(csv_path: Path) -> None:
    catalog = load_catalog(Settings.from_env())
    for t in (BRONZE, SILVER):
        try:
            catalog.purge_table(t)
        except NoSuchTableError:
            pass
    inicio = time.perf_counter()
    filas = append_csv(catalog, BRONZE, csv_path, "real-2021")
    print(f"bronze: {filas} filas en {time.perf_counter() - inicio:.1f} s")


def relote(csv_path: Path) -> None:
    """Agrega el mismo año otra vez (sin borrar), como una republicación con rectificaciones."""
    catalog = load_catalog(Settings.from_env())
    inicio = time.perf_counter()
    filas = append_csv(catalog, BRONZE, csv_path, "real-2021-relote")
    print(f"bronze (relote): {filas} filas en {time.perf_counter() - inicio:.1f} s")


def silver() -> None:
    inicio = time.perf_counter()
    dbt("run", "--select", "poc_produccion")
    duracion = time.perf_counter() - inicio
    filas = load_catalog(Settings.from_env()).load_table(SILVER).scan().to_arrow().num_rows
    print(f"silver: {filas} filas en {duracion:.1f} s")


if __name__ == "__main__":
    fase, *args = sys.argv[1:]
    fases = {"preparar": preparar, "bronze": bronze, "relote": relote, "silver": silver}
    fases[fase](*map(Path, args))
