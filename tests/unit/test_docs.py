"""La documentación no cita archivos, scripts ni comandos que no existen."""

import re
from pathlib import Path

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
    assert "docs/guia-agregar-una-fuente.md" in texto
    assert "docs/adr/README.md" in texto


GUIA = RAIZ / "docs" / "guia-agregar-una-fuente.md"
CARPETA_POR_KIND = {"connection": "connections", "source": "sources", "sink": "sinks"}


def test_yaml_de_la_guia_valida(tmp_path):
    import shutil

    import yaml

    from ducto.spec import load_project

    bloques = re.findall(r"```yaml\n(.*?)```", GUIA.read_text(encoding="utf-8"), flags=re.S)
    assert len(bloques) >= 2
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
