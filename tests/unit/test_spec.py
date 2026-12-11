import json
from pathlib import Path

import pytest

from ducto.errors import SpecError
from ducto.spec import build_json_schema, load_project

REPO = Path(__file__).resolve().parents[2]

CONN = "kind: connection\nname: drop\ntype: s3\nbucket: b\n"
SRC = (
    "kind: source\nname: s1\ntype: file\nconnection: drop\npattern: '*.csv'\n"
    "format: csv\ntarget: {table: bronze.t}\n"
)


def escribir(root: Path, rel: str, texto: str) -> None:
    path = root / "pipelines" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(texto, encoding="utf-8")


def proyecto(tmp_path, conn=CONN, src=SRC):
    escribir(tmp_path, "connections/drop.yaml", conn)
    escribir(tmp_path, "sources/s1.yaml", src)
    return tmp_path


def test_valida_proyecto_real():
    p = load_project(REPO)
    assert {"energia_produccion_pozos", "bcra_tipo_cambio_a3500"} <= set(p.sources)
    src = p.sources["energia_produccion_pozos"]
    assert src.target.namespace == "bronze"
    assert src.target.name == "energia__produccion_pozos"
    assert p.connections[src.connection].bucket == "landing-drop"


def test_proyecto_minimo_valido(tmp_path):
    p = load_project(proyecto(tmp_path))
    assert p.sources["s1"].schema_contract == "evolve"
    assert p.sources["s1"].csv.delimiter == ","


def test_rechaza_campo_desconocido(tmp_path):
    with pytest.raises(SpecError) as e:
        load_project(proyecto(tmp_path, src=SRC.replace("pattern:", "patern:")))
    assert "patern" in str(e.value)
    assert "pipelines/sources/s1.yaml" in str(e.value)


def test_rechaza_conexion_inexistente(tmp_path):
    with pytest.raises(SpecError, match="nope"):
        load_project(proyecto(tmp_path, src=SRC.replace("connection: drop", "connection: nope")))


def test_junta_todos_los_problemas(tmp_path):
    proyecto(tmp_path, conn=CONN.replace("bucket: b\n", ""))
    s2 = SRC.replace("s1", "s2").replace("format: csv", "format: xls")
    escribir(tmp_path, "sources/s2.yaml", s2)
    with pytest.raises(SpecError) as e:
        load_project(tmp_path)
    assert len(e.value.problems) == 2


def test_header_false_exige_column_names(tmp_path):
    with pytest.raises(SpecError, match="column_names"):
        load_project(proyecto(tmp_path, src=SRC + "csv: {header: false}\n"))


def test_nombres_duplicados(tmp_path):
    proyecto(tmp_path)
    escribir(tmp_path, "sources/s1_bis.yaml", SRC)
    with pytest.raises(SpecError, match="duplicado"):
        load_project(tmp_path)


def test_kind_no_coincide_con_la_carpeta(tmp_path):
    proyecto(tmp_path)
    escribir(tmp_path, "sources/c.yaml", CONN.replace("name: drop", "name: otra"))
    with pytest.raises(SpecError, match="kind"):
        load_project(tmp_path)


def test_placeholder_mal_formado(tmp_path):
    with pytest.raises(SpecError, match="placeholder"):
        load_project(proyecto(tmp_path, conn=CONN + "prefix: '${secreto:X}'\n"))


def test_target_sin_namespace(tmp_path):
    with pytest.raises(SpecError, match="target"):
        load_project(proyecto(tmp_path, src=SRC.replace("bronze.t", "t")))


def test_yaml_invalido(tmp_path):
    with pytest.raises(SpecError, match="YAML"):
        load_project(proyecto(tmp_path, src="kind: [source\n"))


def test_json_schema_al_dia():
    actual = json.loads((REPO / "schemas" / "ducto.schema.json").read_text(encoding="utf-8"))
    assert actual == build_json_schema()


# --- sinks retirados (2026-12-10) ---------------------------------------------------------


def test_carpeta_de_sinks_retirada_es_error(tmp_path):
    root = proyecto(tmp_path)
    escribir(root, "sinks/x.yaml", "kind: sink\nname: x\n")
    with pytest.raises(SpecError, match="los sinks se retiraron"):
        load_project(root)


def test_carpeta_de_sinks_vacia_no_molesta(tmp_path):
    root = proyecto(tmp_path)
    (root / "pipelines" / "sinks").mkdir()
    assert set(load_project(root).sources) == {"s1"}


def test_project_no_tiene_sinks(tmp_path):
    assert not hasattr(load_project(proyecto(tmp_path)), "sinks")
