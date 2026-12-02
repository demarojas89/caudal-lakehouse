from datetime import UTC, datetime

import pytest

from ducto.config import load_profile
from ducto.engine import run_source
from ducto.errors import SpecError
from ducto.io.landing import landing_key
from ducto.spec import load_project
from ducto.state.runs import RunLog
from ducto.state.store import StateStore
from tests.integration.conftest import FIXTURES, subir

pytestmark = pytest.mark.integration

FILAS_2021 = 4
FILAS_2022 = 3


def correr(project_dir, **kw):
    return run_source(
        load_project(project_dir), load_profile(project_dir, "local"), "prod_test", **kw
    )


def bronze(catalog, test_ns):
    return catalog.load_table(f"{test_ns}.produccion").scan().to_arrow()


def test_run_source_carga_bronze_y_guarda_estado(
    test_project, store, drop_prefix, catalog, test_ns
):
    subir(store, drop_prefix, "produccion-2021.csv")
    subir(store, drop_prefix, "produccion-2022.csv")
    r = correr(test_project)
    assert r.status == "success", r.error
    assert r.units == 2
    assert r.rows == FILAS_2021 + FILAS_2022
    estado = StateStore(catalog, test_ns).get("prod_test")["files"]
    assert set(estado) == {f"{drop_prefix}produccion-2021.csv", f"{drop_prefix}produccion-2022.csv"}
    assert all(estado.values())
    [ultima] = RunLog(catalog, test_ns).recent("prod_test")
    assert ultima.status == "success" and ultima.run_id == r.run_id and ultima.rows == r.rows


def test_bronze_tiene_metadata_y_texto_crudo(test_project, store, drop_prefix, catalog, test_ns):
    key = subir(store, drop_prefix, "produccion-2021.csv")
    r = correr(test_project)
    t = bronze(catalog, test_ns)
    assert t.num_rows == FILAS_2021
    assert set(t.column("_source").to_pylist()) == {"prod_test"}
    assert set(t.column("_batch_id").to_pylist()) == {r.run_id}
    assert set(t.column("_file").to_pylist()) == {key}
    assert t.column_names[0] == "idempresa"  # sin BOM
    assert "COMPAÑÍA AÑELO S.A." in t.column("empresa").to_pylist()
    assert str(t.schema.field("prod_pet").type) in ("string", "large_string")


def test_reejecutar_no_relee_archivos(test_project, store, drop_prefix, catalog, test_ns):
    subir(store, drop_prefix, "produccion-2021.csv")
    correr(test_project)
    r = correr(test_project)
    assert (r.status, r.units, r.rows) == ("success", 0, 0)
    assert bronze(catalog, test_ns).num_rows == FILAS_2021


def test_archivo_republicado_se_vuelve_a_cargar(test_project, store, drop_prefix, catalog, test_ns):
    subir(store, drop_prefix, "produccion-2021.csv")
    subir(store, drop_prefix, "produccion-2022.csv")
    correr(test_project)
    original = (FIXTURES / "produccion-2021.csv").read_bytes()
    subir(store, drop_prefix, "produccion-2021.csv", original.replace(b"1200.5", b"1250.0"))
    r = correr(test_project)
    assert (r.units, r.rows) == (1, FILAS_2021)
    assert bronze(catalog, test_ns).num_rows == 2 * FILAS_2021 + FILAS_2022


def test_landing_guarda_el_crudo(test_project, store, drop_prefix, base_profile):
    subir(store, drop_prefix, "produccion-2021.csv")
    now = datetime(2026, 12, 2, 15, tzinfo=UTC)
    r = correr(test_project, now=now)
    key = landing_key("prod_test", now.date(), r.run_id, "produccion-2021.csv")
    landing = base_profile.storage.landing_bucket
    try:
        assert store.read(landing, key) == (FIXTURES / "produccion-2021.csv").read_bytes()
    finally:
        store.delete_prefix(landing, f"prod_test/{now:%Y-%m-%d}/{r.run_id}/")


def test_sin_archivos_es_exito_con_cero_filas(test_project, catalog, test_ns):
    r = correr(test_project)
    assert (r.status, r.units, r.rows) == ("success", 0, 0)
    assert RunLog(catalog, test_ns).recent("prod_test")[0].status == "success"


def test_archivo_malformado_falla_y_no_avanza_estado(
    test_project, store, drop_prefix, catalog, test_ns
):
    subir(store, drop_prefix, "produccion-2021.csv")
    roto = (FIXTURES / "produccion-2022.csv").read_bytes() + b"1,2,3\n" + b"x," * 40 + b"x\n"
    subir(store, drop_prefix, "produccion-2022.csv", roto)
    r = correr(test_project)
    assert r.status == "failed"
    assert "produccion-2022.csv" in r.error
    assert r.units == 1 and r.rows == FILAS_2021
    estado = StateStore(catalog, test_ns).get("prod_test")["files"]
    assert set(estado) == {f"{drop_prefix}produccion-2021.csv"}
    assert bronze(catalog, test_ns).num_rows == FILAS_2021
    assert RunLog(catalog, test_ns).recent("prod_test")[0].status == "failed"


def test_source_inexistente(test_project):
    with pytest.raises(SpecError, match="prod_test"):
        run_source(load_project(test_project), load_profile(test_project, "local"), "nope")
