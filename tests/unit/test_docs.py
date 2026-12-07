"""La documentación no cita archivos, scripts ni comandos que no existen."""

import re
import shutil
from pathlib import Path

import pytest
import yaml

from ducto.spec import load_project

RAIZ = Path(__file__).resolve().parents[2]
CARPETAS = (
    "scripts|infra|docs|pipelines|transform|dashboard|orchestration|profiles|mock_api|ducto|"
    "schemas|tests|\\.github"
)


def rutas_citadas(texto: str) -> set[str]:
    rutas = {
        m.rstrip(".,:;)") for m in re.findall(rf"(?<![\w/.])(?:{CARPETAS})/[\w./*<>-]*", texto)
    }
    # Módulos: `python -m scripts.dashboard.snapshot` → scripts/dashboard/snapshot.py
    rutas |= {m.replace(".", "/") + ".py" for m in re.findall(r"-m (scripts(?:\.\w+)+)", texto)}
    return {r for r in rutas if "<" not in r and "*" not in r}


def test_readme_referencia_archivos_existentes():
    citadas = rutas_citadas((RAIZ / "README.md").read_text(encoding="utf-8"))
    assert len(citadas) >= 15
    faltan = sorted(r for r in citadas if not (RAIZ / r).exists())
    assert not faltan, faltan


def test_readme_cita_la_guia_y_los_adrs():
    texto = (RAIZ / "README.md").read_text(encoding="utf-8")
    assert "docs/guias/agregar-una-fuente.md" in texto
    assert "docs/adr/README.md" in texto


def test_readme_dibuja_la_arquitectura_con_mermaid():
    texto = (RAIZ / "README.md").read_text(encoding="utf-8")
    assert "```mermaid" in texto
    assert "┌" not in texto and "─►" not in texto


GUIAS = {"agregar-una-fuente.md": 2, "agregar-un-destino.md": 2}
CARPETA_POR_KIND = {"connection": "connections", "source": "sources", "sink": "sinks"}


@pytest.mark.parametrize("guia,minimo", GUIAS.items())
def test_yaml_de_las_guias_valida(guia, minimo, tmp_path):
    archivo = RAIZ / "docs" / "guias" / guia
    if guia != "agregar-una-fuente.md" and not archivo.exists():
        pytest.skip(f"{guia} todavía no existe")
    bloques = re.findall(r"```yaml\n(.*?)```", archivo.read_text(encoding="utf-8"), flags=re.S)
    assert len(bloques) >= minimo
    pipelines = tmp_path / "pipelines"
    shutil.copytree(RAIZ / "pipelines", pipelines)
    nuevos = []
    for bloque in bloques:
        doc = yaml.safe_load(bloque)
        destino = pipelines / CARPETA_POR_KIND[doc["kind"]] / f"{doc['name']}.yaml"
        assert not destino.exists(), f"la guía pisa {destino.name}"
        destino.write_text(bloque, encoding="utf-8")
        nuevos.append(doc["name"])
    proyecto = load_project(tmp_path)
    for nombre in nuevos:
        assert nombre in {**proyecto.connections, **proyecto.sources, **proyecto.sinks}


def test_readme_cubre_los_tres_sistemas():
    texto = (RAIZ / "README.md").read_text(encoding="utf-8")
    assert "scripts/setup/configure-hosts.sh" in texto
    assert "scripts/dev/verificar-entorno.sh" in texto
    assert "configure-hosts-wsl.sh" not in texto
    for sistema in ("macOS", "Ubuntu", "WSL2"):
        assert sistema in texto, sistema


# Páginas de docs/ y sus enlaces: archivo y ancla tienen que existir (GitHub arma el ancla con
# el texto del encabezado, conservando acentos y ñ).
PAGINAS = sorted([*(RAIZ / "docs").glob("*.md"), *(RAIZ / "docs" / "guias").glob("*.md")])


def _id(p: Path) -> str:
    return str(p.relative_to(RAIZ))


def slug_github(titulo: str) -> str:
    texto = re.sub(r"[^\w\- ]", "", titulo.strip().lower())
    return texto.replace(" ", "-")


def _sin_codigo(texto: str) -> str:
    return re.sub(r"^```.*?^```", "", texto, flags=re.S | re.M)


def _anclas(archivo: Path) -> set[str]:
    texto = _sin_codigo(archivo.read_text(encoding="utf-8"))
    anclas, vistas = set(), {}
    for titulo in re.findall(r"^#{1,6} +(.+?)\s*#*$", texto, flags=re.M):
        base = slug_github(re.sub(r"[`*]|\[([^\]]*)\]\([^)]*\)", r"\1", titulo))
        n = vistas.get(base, 0)
        vistas[base] = n + 1
        anclas.add(base if n == 0 else f"{base}-{n}")
    return anclas


def enlaces_rotos(archivo: Path) -> list[str]:
    texto = _sin_codigo(archivo.read_text(encoding="utf-8"))
    rotos = []
    for destino in re.findall(r"\[[^\]]*\]\(([^)\s]+)\)", texto):
        if re.match(r"(https?|mailto):", destino):
            continue
        ruta, _, ancla = destino.partition("#")
        objetivo = (archivo.parent / ruta).resolve() if ruta else archivo
        if not objetivo.exists():
            rotos.append(destino)
        elif ancla and objetivo.suffix == ".md" and ancla not in _anclas(objetivo):
            rotos.append(destino)
    return rotos


def test_slug_github():
    assert slug_github("¿Por qué así?") == "por-qué-así"
    assert slug_github("0. Antes de empezar") == "0-antes-de-empezar"
    assert slug_github("dbt + DuckDB") == "dbt--duckdb"


def test_anclas_conservan_el_guion_bajo(tmp_path):
    pagina = tmp_path / "p.md"
    pagina.write_text("## La materialización `iceberg_table`\n", encoding="utf-8")
    assert _anclas(pagina) == {"la-materialización-iceberg_table"}


# Copias generadas por scripts/orquestacion/preparar.sh: no están en git (ni en el CI).
GENERADAS = ("orchestration/include/caudal/",)


@pytest.mark.parametrize("pagina", PAGINAS, ids=_id)
def test_paginas_citan_rutas_existentes(pagina):
    # Los ejemplos de las guías se llaman demo_*: son archivos que el lector crea.
    citadas = rutas_citadas(pagina.read_text(encoding="utf-8"))
    faltan = sorted(
        r
        for r in citadas
        if not (RAIZ / r).exists() and "demo_" not in r and not r.startswith(GENERADAS)
    )
    assert not faltan, faltan


@pytest.mark.parametrize("pagina", [RAIZ / "README.md", *PAGINAS], ids=_id)
def test_enlaces_relativos_existen(pagina):
    assert enlaces_rotos(pagina) == []


def test_readme_empieza_la_documentacion_por_el_mapa():
    texto = (RAIZ / "README.md").read_text(encoding="utf-8")
    assert "docs/README.md" in texto


def test_mapa_enlaza_todas_las_paginas():
    mapa = RAIZ / "docs" / "README.md"
    assert mapa.exists()
    enlazadas = {
        (mapa.parent / destino.partition("#")[0]).resolve()
        for destino in re.findall(r"\]\(([^)\s]+)\)", mapa.read_text(encoding="utf-8"))
        if not destino.startswith("http")
    }
    faltan = [
        _id(p) for p in PAGINAS if p.name not in ("PLAN.md", "README.md") and p not in enlazadas
    ]
    assert not faltan, faltan
