"""Corre `ducto run source` como subprocess y traduce el resultado para el orquestador.

Los secretos no pasan por acá: el subprocess hereda el entorno del worker y `ducto` resuelve
`${secret:...}` por su cuenta.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable


class SinDatosNuevos(Exception):
    """La corrida terminó bien pero sin filas nuevas: no hay que publicar el Asset."""

    def __init__(self, resultado: dict):
        super().__init__(
            f"{resultado.get('name')}: sin filas nuevas (run {resultado.get('run_id')})"
        )
        self.resultado = resultado


class DuctoFallo(Exception):
    """`ducto` terminó con error. El mensaje es el de `ducto`."""


def comando_source(ducto_bin: str, project_dir: str, source: str) -> list[str]:
    return [ducto_bin, "run", "source", source, "--json", "--project-dir", project_dir]


def _ultima_linea_json(stdout: str) -> dict | None:
    for linea in reversed(stdout.strip().splitlines()):
        try:
            valor = json.loads(linea)
        except ValueError:
            continue
        if isinstance(valor, dict):
            return valor
    return None


def correr_source(
    source: str,
    *,
    ducto_bin: str,
    project_dir: str,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> dict:
    """Devuelve el resultado de `ducto` (dict). `SinDatosNuevos` si no hubo filas."""
    proc = runner(comando_source(ducto_bin, project_dir, source), capture_output=True, text=True)
    resultado = _ultima_linea_json(proc.stdout or "")
    if proc.returncode != 0:
        if resultado and resultado.get("error"):
            raise DuctoFallo(f"{source}: {resultado['error']}")
        cola = "\n".join((proc.stderr or "").strip().splitlines()[-20:])
        raise DuctoFallo(f"{source}: ducto terminó con código {proc.returncode}\n{cola}")
    if resultado is None:
        raise DuctoFallo(f"{source}: ducto no devolvió el resultado en JSON")
    if resultado.get("status") != "success" or not isinstance(resultado.get("rows"), int):
        raise DuctoFallo(f"{source}: respuesta JSON inesperada de ducto: {resultado}")
    if resultado["rows"] == 0:
        raise SinDatosNuevos(resultado)
    return resultado
