"""La imagen de la API simulada instala exactamente las versiones de `uv.lock`.

Con solo FastAPI y uvicorn fijados, un `opentelemetry-api` nuevo (1.46.0) entró al reconstruir
la imagen y rompió FastAPI 0.165 (`/health` respondía 500).
"""

import re
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def _normalizar(nombre: str) -> str:
    return re.sub(r"[-_.]+", "-", nombre).lower()


def _versiones_lock() -> dict[str, str]:
    lock = tomllib.loads((RAIZ / "uv.lock").read_text(encoding="utf-8"))
    return {_normalizar(p["name"]): p["version"] for p in lock["package"] if "version" in p}


def _requirements() -> dict[str, str]:
    fijados = {}
    for linea in (RAIZ / "mock_api" / "requirements.txt").read_text(encoding="utf-8").splitlines():
        linea = linea.split("#", 1)[0].strip()
        if not linea:
            continue
        nombre, sep, version = linea.partition("==")
        assert sep, f"sin versión fijada: {linea!r}"
        fijados[_normalizar(nombre)] = version.strip()
    return fijados


def test_requirements_de_mock_api_fijados_como_en_uv_lock():
    lock = _versiones_lock()
    distintos = {
        nombre: (version, lock.get(nombre))
        for nombre, version in _requirements().items()
        if lock.get(nombre) != version
    }
    assert not distintos, distintos


def test_requirements_de_mock_api_incluyen_las_transitivas():
    faltan = {"starlette", "pydantic", "pydantic-core", "anyio", "opentelemetry-api"} - set(
        _requirements()
    )
    assert not faltan, faltan
