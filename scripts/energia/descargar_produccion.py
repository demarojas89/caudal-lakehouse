"""Descarga los CSV anuales de producción por pozo y los deja en el bucket de llegada.

Script auxiliar, fuera del framework (spec 7.1): simula la "llegada de archivos".
Por año prueba el portal (API CKAN) y, si no responde o no tiene el año, las capturas de
Internet Archive, de la más nueva a la más vieja, hasta que una tenga el encabezado esperado.

    uv run python -m scripts.energia.descargar_produccion --desde 2018 [--hasta 2026]
    uv run python -m scripts.energia.descargar_produccion --solo-listar

Credenciales y endpoint S3 de las variables S3_* (ver .env.example).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

import s3fs
import yaml

FUENTES = Path(__file__).with_name("fuentes.yaml")
USER_AGENT = "caudal-lakehouse-script/0.1"
TIMEOUT = 60  # segundos sin recibir datos (por lectura)
# archive.org a veces entrega a ~80 KB/s (lento pero sirve) y a veces deja de mandar datos sin
# cortar la conexión. Se corta si en una ventana de 5 min llega menos de 1 MB, o a las 2 h.
PLAZO_DESCARGA_S = 2 * 3600
VENTANA_S = 5 * 60
MINIMO_POR_VENTANA = 1_000_000
INTENTOS_POR_URL = 2
_BOM = b"\xef\xbb\xbf"


def _archivo(anio: int, plantilla: str = "produccin-de-pozos-de-gas-y-petrleo-{anio}.csv") -> str:
    return plantilla.format(anio=anio)


def elegir_recurso(package: dict, anio: int, plantilla: str | None = None) -> str | None:
    """URL del CSV del año en la respuesta `package_show` (excluye la variante DDJJ)."""
    nombre = _archivo(anio, plantilla) if plantilla else _archivo(anio)
    for recurso in package.get("result", {}).get("resources", []):
        url = recurso.get("url", "")
        if url.rsplit("/", 1)[-1] == nombre:
            return url
    return None


def elegir_capturas(cdx: list[list[str]], anio: int, plantilla: str | None = None) -> list[str]:
    """URLs de descarga de Internet Archive para el año, de la más nueva a la más vieja.

    `cdx` es la respuesta JSON de la API CDX (primera fila = encabezado). Solo estado 200.
    """
    nombre = _archivo(anio, plantilla) if plantilla else _archivo(anio)
    filas = [f for f in cdx[1:] if len(f) >= 3]
    validas = [
        (ts, original)
        for ts, original, estado, *_ in filas
        if estado == "200" and original.rsplit("/", 1)[-1] == nombre
    ]
    validas.sort(reverse=True)
    return [f"https://web.archive.org/web/{ts}id_/{original}" for ts, original in validas]


def parece_csv_de_produccion(primera_linea: bytes) -> bool:
    encabezado = primera_linea.removeprefix(_BOM).split(b"\n", 1)[0].lower()
    return b"idpozo" in encabezado and b"anio" in encabezado


def tiene_filas(inicio: bytes) -> bool:
    """True si después del encabezado hay al menos una fila con datos."""
    _, _, resto = inicio.partition(b"\n")
    return bool(resto.strip())


def _get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=TIMEOUT)  # noqa: S310 — URLs de fuentes.yaml


def _get_json(url: str):
    with _get(url) as resp:
        return json.load(resp)


def copiar_con_plazo(
    origen,
    destino,
    plazo_s: float,
    reloj=time.monotonic,
    ventana_s: float = VENTANA_S,
    minimo: int = MINIMO_POR_VENTANA,
) -> None:
    """Copia por bloques. Lanza TimeoutError si supera `plazo_s` en total o si en una ventana
    de `ventana_s` segundos llegan menos de `minimo` bytes (descarga estancada)."""
    inicio = ventana_inicio = reloj()
    copiados = ventana_bytes = 0
    while chunk := origen.read(1024 * 1024):
        destino.write(chunk)
        copiados += len(chunk)
        ahora = reloj()
        if ahora - inicio > plazo_s:
            raise TimeoutError(f"la descarga superó el plazo de {plazo_s:.0f} s")
        if ahora - ventana_inicio >= ventana_s:
            if copiados - ventana_bytes < minimo:
                raise TimeoutError(
                    f"descarga estancada: {copiados - ventana_bytes} bytes en {ventana_s:.0f} s"
                )
            ventana_inicio, ventana_bytes = ahora, copiados


def _descargar(url: str, destino: Path) -> bool:
    """Descarga en streaming. Devuelve False si el contenido no parece el CSV esperado."""
    try:
        with _get(url) as resp, destino.open("wb") as f:
            inicio = resp.read(4096)
            if not parece_csv_de_produccion(inicio):
                return False
            if not tiene_filas(inicio):
                print(f"    sin filas (solo encabezado): {url}", file=sys.stderr)
                return False
            f.write(inicio)
            copiar_con_plazo(resp, f, PLAZO_DESCARGA_S)
            esperado = resp.headers.get("Content-Length")
        if esperado and destino.stat().st_size != int(esperado):
            print(
                f"    incompleto {url}: {destino.stat().st_size} de {esperado} bytes",
                file=sys.stderr,
            )
            return False
        return True
    except OSError as e:  # TimeoutError es subclase de OSError
        print(f"    falló {url}: {e}", file=sys.stderr)
        return False


def _candidatas(cfg: dict, anio: int, package: dict | None, cdx: list | None) -> list[str]:
    urls = []
    if package is not None:
        url = elegir_recurso(package, anio, cfg["archivo_origen"])
        if url:
            urls.append(url)
    if cdx is not None:
        urls += elegir_capturas(cdx, anio, cfg["archivo_origen"])
    return urls


def _s3() -> s3fs.S3FileSystem:
    return s3fs.S3FileSystem(
        key=os.environ["S3_ACCESS_KEY"],
        secret=os.environ["S3_SECRET_KEY"],
        client_kwargs={
            "endpoint_url": os.environ["S3_ENDPOINT"],
            "region_name": os.environ["S3_REGION"],
        },
        config_kwargs={"s3": {"addressing_style": "path"}},
        skip_instance_cache=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--desde", type=int, default=2018)
    parser.add_argument("--hasta", type=int, default=date.today().year)
    parser.add_argument("--solo-listar", action="store_true", help="No descarga ni sube.")
    args = parser.parse_args(argv)
    cfg = yaml.safe_load(FUENTES.read_text(encoding="utf-8"))

    package = None
    try:
        query = urllib.parse.urlencode({"id": cfg["dataset_id"]})
        package = _get_json(f"{cfg['ckan_api']}?{query}")
        print("portal: OK")
    except OSError as e:
        print(f"portal: no responde ({e}); se usa Internet Archive", file=sys.stderr)
    cdx = None
    try:
        query = urllib.parse.urlencode(
            {"url": cfg["cdx_url"], "output": "json", "fl": "timestamp,original,statuscode"}
        )
        cdx = _get_json(f"{cfg['cdx_api']}?{query}")
    except OSError as e:
        print(f"internet archive: no responde ({e})", file=sys.stderr)

    destino = cfg["destino"]
    subidos, faltantes = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for anio in range(args.desde, args.hasta + 1):
            urls = _candidatas(cfg, anio, package, cdx)
            print(f"{anio}: {len(urls)} candidata(s)")
            if args.solo_listar:
                for url in urls:
                    print(f"    {url}")
                continue
            archivo = Path(tmp) / f"{anio}.csv"
            intentos = (u for u in urls for _ in range(INTENTOS_POR_URL))
            origen = next((u for u in intentos if _descargar(u, archivo)), None)
            if origen is None:
                faltantes.append(anio)
                print(f"    {anio}: no se consiguió una copia válida", file=sys.stderr)
                continue
            key = f"{destino['bucket']}/{destino['prefijo']}{destino['archivo'].format(anio=anio)}"
            _s3().put_file(str(archivo), key)
            mb = archivo.stat().st_size / 1e6
            print(f"    subido s3://{key} ({mb:.0f} MB) desde {origen}")
            subidos.append(anio)
            archivo.unlink()

    if args.solo_listar:
        return 0
    print(f"subidos: {subidos or 'ninguno'}; faltantes: {faltantes or 'ninguno'}")
    return 0 if subidos else 1


if __name__ == "__main__":
    sys.exit(main())
