import pytest
from typer.testing import CliRunner

from ducto.cli import app
from ducto.errors import SpecError
from ducto.spec import SINK_TYPES, FileSink, RestSink, build_json_schema, load_project
from tests.unit.test_spec import escribir

REST_CONN = (
    "kind: connection\nname: partner\ntype: rest_api\nbase_url: http://api.example\n"
    "auth: {type: bearer, token: '${secret:TOKEN}'}\n"
)
S3_CONN = "kind: connection\nname: exports\ntype: s3\nbucket: exports\n"
REST_SINK = (
    "kind: sink\nname: reporte\ntype: rest_api\nconnection: partner\n"
    "model: gold.mart_x\nrequest: {path: /v1/reportes/x}\n"
)
FILE_SINK = "kind: sink\nname: export\ntype: file\nconnection: exports\nmodel: gold.fct_x\n"


def proyecto(tmp_path, *sinks: tuple[str, str]):
    escribir(tmp_path, "connections/partner.yaml", REST_CONN)
    escribir(tmp_path, "connections/exports.yaml", S3_CONN)
    for archivo, texto in sinks:
        escribir(tmp_path, f"sinks/{archivo}", texto)
    return tmp_path


def test_rest_sink_minimo(tmp_path):
    s = load_project(proyecto(tmp_path, ("r.yaml", REST_SINK))).sinks["reporte"]
    assert isinstance(s, RestSink)
    assert s.request.method == "POST"
    assert s.batch_size == 500
    assert s.filter.type == "all"
    assert s.records_key is None and s.fields is None
    assert s.triggers == ["gold.mart_x"]


def test_file_sink_minimo(tmp_path):
    s = load_project(proyecto(tmp_path, ("f.yaml", FILE_SINK))).sinks["export"]
    assert isinstance(s, FileSink)
    assert s.format == "parquet"
    assert s.triggers == ["gold.fct_x"]


def test_filtro_latest(tmp_path):
    texto = REST_SINK + "filter: {type: latest, field: mes}\n"
    s = load_project(proyecto(tmp_path, ("r.yaml", texto))).sinks["reporte"]
    assert s.filter.type == "latest"
    assert s.filter.field == "mes"


def test_filtro_latest_sin_field_falla(tmp_path):
    with pytest.raises(SpecError, match="field"):
        load_project(proyecto(tmp_path, ("r.yaml", REST_SINK + "filter: {type: latest}\n")))


def test_sink_con_schedule_falla(tmp_path):
    with pytest.raises(SpecError, match="schedule"):
        load_project(proyecto(tmp_path, ("r.yaml", REST_SINK + "schedule: '0 1 * * *'\n")))


def test_depends_on_explicito(tmp_path):
    texto = REST_SINK + "depends_on: [gold.a, gold.b]\n"
    s = load_project(proyecto(tmp_path, ("r.yaml", texto))).sinks["reporte"]
    assert s.triggers == ["gold.a", "gold.b"]


def test_fields_y_records_key(tmp_path):
    texto = REST_SINK + "records_key: registros\nfields: {periodo: mes, operadora: empresa}\n"
    s = load_project(proyecto(tmp_path, ("r.yaml", texto))).sinks["reporte"]
    assert s.records_key == "registros"
    assert s.fields == {"periodo": "mes", "operadora": "empresa"}


def test_put_y_batch(tmp_path):
    texto = REST_SINK.replace("{path: /v1/reportes/x}", "{method: PUT, path: /v1/x}")
    s = load_project(proyecto(tmp_path, ("r.yaml", texto + "batch_size: 10\n"))).sinks["reporte"]
    assert s.request.method == "PUT"
    assert s.batch_size == 10


def test_batch_size_cero_falla(tmp_path):
    with pytest.raises(SpecError, match="batch_size"):
        load_project(proyecto(tmp_path, ("r.yaml", REST_SINK + "batch_size: 0\n")))


def test_sink_rest_necesita_conexion_rest(tmp_path):
    texto = REST_SINK.replace("connection: partner", "connection: exports")
    with pytest.raises(SpecError, match="sink rest_api necesita una conexión rest_api"):
        load_project(proyecto(tmp_path, ("r.yaml", texto)))


def test_sink_file_necesita_conexion_s3(tmp_path):
    texto = FILE_SINK.replace("connection: exports", "connection: partner")
    with pytest.raises(SpecError, match="sink file necesita una conexión s3"):
        load_project(proyecto(tmp_path, ("f.yaml", texto)))


def test_sink_conexion_inexistente(tmp_path):
    texto = FILE_SINK.replace("connection: exports", "connection: nada")
    with pytest.raises(SpecError, match="no existe la conexión 'nada'"):
        load_project(proyecto(tmp_path, ("f.yaml", texto)))


def test_sink_kind_equivocado(tmp_path):
    with pytest.raises(SpecError, match="kind"):
        load_project(
            proyecto(tmp_path, ("r.yaml", REST_SINK.replace("kind: sink", "kind: source")))
        )


def test_sink_nombre_repetido(tmp_path):
    with pytest.raises(SpecError, match="duplicado"):
        load_project(proyecto(tmp_path, ("a.yaml", REST_SINK), ("b.yaml", REST_SINK)))


def test_sink_types_registrados():
    assert set(SINK_TYPES) == {"rest_api", "file"}


def test_json_schema_incluye_sinks():
    kinds = {
        opt.get("properties", {}).get("kind", {}).get("const")
        for opt in build_json_schema()["$defs"].values()
    }
    assert "sink" in kinds


def test_validate_cuenta_sinks(tmp_path):
    proyecto(tmp_path, ("r.yaml", REST_SINK), ("f.yaml", FILE_SINK))
    r = CliRunner().invoke(app, ["validate", "--project-dir", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "2 sinks" in r.output


def test_list_muestra_sinks(tmp_path):
    proyecto(tmp_path, ("r.yaml", REST_SINK))
    r = CliRunner().invoke(app, ["list", "--project-dir", str(tmp_path)])
    assert "reporte  sink:rest_api  gold.mart_x" in r.output
