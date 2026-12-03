import pytest

from ducto.errors import SpecError
from ducto.spec import load_project
from tests.unit.test_spec import escribir

CONN = (
    "kind: connection\nname: api\ntype: rest_api\nbase_url: http://api.example\n"
    "auth: {type: api_key, in: header, name: X-Api-Key, value: '${secret:API_KEY}'}\n"
)
SRC = (
    "kind: source\nname: precios\ntype: rest_api\nconnection: api\n"
    "request: {path: /v1/precios, params: {desde: '{{ incremental.start }}', "
    "hasta: '{{ run.date }}'}}\n"
    "pagination: {type: offset, offset_param: offset, limit_param: limit, page_size: 100}\n"
    "records_path: '$.data[*]'\n"
    "incremental: {field: fecha, initial: 2018-01-01, lookback: 7d}\n"
    "target: {table: bronze.precios}\n"
)


def proyecto(tmp_path, conn=CONN, src=SRC):
    escribir(tmp_path, "connections/api.yaml", conn)
    escribir(tmp_path, "sources/precios.yaml", src)
    return tmp_path


def test_rest_minimo_valido(tmp_path):
    p = load_project(proyecto(tmp_path))
    s = p.sources["precios"]
    assert s.pagination.page_size == 100
    assert s.incremental.lookback == "7d"
    assert p.connections["api"].auth.in_ == "header"
    assert p.connections["api"].retry.max_attempts == 5


def test_api_key_literal_es_error(tmp_path):
    with pytest.raises(SpecError, match="secret"):
        load_project(proyecto(tmp_path, conn=CONN.replace("'${secret:API_KEY}'", "abc123")))


def test_bearer_con_secret_ok(tmp_path):
    conn = CONN.replace(
        "auth: {type: api_key, in: header, name: X-Api-Key, value: '${secret:API_KEY}'}",
        "auth: {type: bearer, token: '${secret:TOKEN}'}",
    )
    assert load_project(proyecto(tmp_path, conn=conn)).connections["api"].auth.type == "bearer"


def test_bearer_literal_es_error(tmp_path):
    conn = CONN.replace(
        "auth: {type: api_key, in: header, name: X-Api-Key, value: '${secret:API_KEY}'}",
        "auth: {type: bearer, token: abc}",
    )
    with pytest.raises(SpecError, match="secret"):
        load_project(proyecto(tmp_path, conn=conn))


def test_sin_auth_es_none(tmp_path):
    conn = "kind: connection\nname: api\ntype: rest_api\nbase_url: http://api.example\n"
    assert load_project(proyecto(tmp_path, conn=conn)).connections["api"].auth.type == "none"


def test_cursor_exige_path_o_link(tmp_path):
    src = SRC.replace(
        "pagination: {type: offset, offset_param: offset, limit_param: limit, page_size: 100}",
        "pagination: {type: cursor}",
    )
    with pytest.raises(SpecError, match="cursor"):
        load_project(proyecto(tmp_path, src=src))


def test_cursor_con_link_ok(tmp_path):
    src = SRC.replace(
        "pagination: {type: offset, offset_param: offset, limit_param: limit, page_size: 100}",
        "pagination: {type: cursor, link_header: true}",
    )
    assert load_project(proyecto(tmp_path, src=src)).sources["precios"].pagination.link_header


def test_records_path_invalido(tmp_path):
    with pytest.raises(SpecError, match="records_path"):
        load_project(proyecto(tmp_path, src=SRC.replace("'$.data[*]'", "'$.data[['")))


def test_plantilla_desconocida(tmp_path):
    with pytest.raises(SpecError, match="plantilla"):
        load_project(proyecto(tmp_path, src=SRC.replace("{{ run.date }}", "{{ run.mes }}")))


def test_plantilla_sin_incremental(tmp_path):
    src = SRC.replace("incremental: {field: fecha, initial: 2018-01-01, lookback: 7d}\n", "")
    with pytest.raises(SpecError, match="incremental"):
        load_project(proyecto(tmp_path, src=src))


def test_lookback_invalido(tmp_path):
    with pytest.raises(SpecError, match="lookback"):
        load_project(proyecto(tmp_path, src=SRC.replace("lookback: 7d", "lookback: 7 dias")))


def test_source_rest_con_conexion_s3_es_error(tmp_path):
    conn = "kind: connection\nname: api\ntype: s3\nbucket: b\n"
    with pytest.raises(SpecError, match="rest_api"):
        load_project(proyecto(tmp_path, conn=conn))
