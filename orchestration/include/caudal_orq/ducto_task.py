"""Corre `ducto run source|sink` como subprocess y traduce el resultado para el orquestador.

Los secretos no pasan por acá: el subprocess hereda el entorno del worker y `ducto` resuelve
`${secret:...}` por su cuenta.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable


class SinDatosNuevos(Exception):
    """La corrida terminó bien sin nada nuevo (source sin filas, sink sin cambios): la tarea
    queda `skipped` y no se publica el Asset."""

    def __init__(self, resultado: dict, motivo: str = "sin filas nuevas"):
        super().__init__(f"{resultado.get('name')}: {motivo} (run {resultado.get('run_id')})")
        self.resultado = resultado


class DuctoFallo(Exception):
    """`ducto` terminó con error. El mensaje es el de `ducto`."""


def comando_source(ducto_bin: str, project_dir: str, source: str) -> list[str]:
    return [ducto_bin, "run", "source", source, "--json", "--project-dir", project_dir]


def comando_sink(ducto_bin: str, project_dir: str, sink: str) -> list[str]:
    return [ducto_bin, "run", "sink", sink, "--json", "--project-dir", project_dir]


def _ultima_linea_json(stdout: str) -> dict | None:
    for linea in reversed(stdout.strip().splitlines()):
        try:
            valor = json.loads(linea)
        except ValueError:
            continue
        if isinstance(valor, dict):
            return valor
    return None


def _correr(
    cmd: list[str], name: str, runner: Callable[..., subprocess.CompletedProcess], ok: set[str]
) -> dict:
    proc = runner(cmd, capture_output=True, text=True)
    resultado = _ultima_linea_json(proc.stdout or "")
    if proc.returncode != 0:
        if resultado and resultado.get("error"):
            raise DuctoFallo(f"{name}: {resultado['error']}")
        cola = "\n".join((proc.stderr or "").strip().splitlines()[-20:])
        raise DuctoFallo(f"{name}: ducto terminó con código {proc.returncode}\n{cola}")
    if resultado is None:
        raise DuctoFallo(f"{name}: ducto no devolvió el resultado en JSON")
    if resultado.get("status") not in ok or not isinstance(resultado.get("rows"), int):
        raise DuctoFallo(f"{name}: respuesta JSON inesperada de ducto: {resultado}")
    return resultado


def correr_source(
    source: str,
    *,
    ducto_bin: str,
    project_dir: str,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> dict:
    """Devuelve el resultado de `ducto` (dict). `SinDatosNuevos` si no hubo filas."""
    resultado = _correr(comando_source(ducto_bin, project_dir, source), source, runner, {"success"})
    if resultado["rows"] == 0:
        raise SinDatosNuevos(resultado)
    return resultado


def correr_sink(
    sink: str,
    *,
    ducto_bin: str,
    project_dir: str,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> dict:
    """Devuelve el resultado de `ducto` (dict). `SinDatosNuevos` si gold no cambió desde la
    última publicación."""
    resultado = _correr(
        comando_sink(ducto_bin, project_dir, sink), sink, runner, {"success", "skipped"}
    )
    if resultado["status"] == "skipped":
        raise SinDatosNuevos(resultado, "sin cambios desde la última publicación")
    return resultado
