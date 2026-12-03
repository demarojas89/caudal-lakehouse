import pytest
from fastapi.testclient import TestClient

from mock_api.app import create_app

KEY, TOKEN = "k-test", "t-test"


@pytest.fixture
def api():
    return TestClient(create_app(api_key=KEY, token=TOKEN))


def test_health(api):
    assert api.get("/health").json() == {"status": "ok"}


def test_precios_offset_y_total(api):
    r = api.get("/v1/precios", params={"offset": 20, "limit": 10}, headers={"X-Api-Key": KEY})
    body = r.json()
    assert r.status_code == 200
    assert body["meta"]["total"] == 25
    assert len(body["data"]) == 5
    assert body["data"][0]["fecha"] == "2024-01-21"


def test_precios_filtra_por_fecha(api):
    r = api.get(
        "/v1/precios",
        params={"desde": "2024-01-10", "hasta": "2024-01-12", "offset": 0, "limit": 100},
        headers={"X-Api-Key": KEY},
    )
    assert [d["fecha"] for d in r.json()["data"]] == ["2024-01-10", "2024-01-11", "2024-01-12"]
    assert r.json()["meta"]["total"] == 3


def test_precios_sin_api_key_401(api):
    assert api.get("/v1/precios").status_code == 401
    assert api.get("/v1/precios", headers={"X-Api-Key": "otra"}).status_code == 401


def test_pozos_page_y_bearer(api):
    h = {"Authorization": f"Bearer {TOKEN}"}
    r = api.get("/v1/pozos", params={"page": 3, "per_page": 10}, headers=h)
    assert [p["id"] for p in r.json()["items"]] == list(range(21, 26))
    assert "Añelo" in r.json()["items"][0]["nombre"]
    assert api.get("/v1/pozos").status_code == 401


def test_eventos_cursor_hasta_null(api):
    cursor, total = None, 0
    for _ in range(10):
        body = api.get("/v1/eventos", params={"cursor": cursor} if cursor else {}).json()
        total += len(body["data"])
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert total == 25


def test_lecturas_link_header(api):
    r = api.get("/v1/lecturas")
    assert 'rel="next"' in r.headers["Link"]
    assert "page=2" in r.headers["Link"]
    assert "Link" not in api.get("/v1/lecturas", params={"page": 3}).headers


def test_inestable_falla_n_veces(api):
    codes = [
        api.get("/v1/inestable", params={"falla": 2, "clave": "x"}).status_code for _ in range(3)
    ]
    assert codes == [503, 503, 200]
    api.post("/v1/reset")
    assert api.get("/v1/inestable", params={"falla": 1, "clave": "x"}).status_code == 503


def test_limitado_429_retry_after(api):
    r1 = api.get("/v1/limitado")
    r2 = api.get("/v1/limitado")
    assert r1.status_code == 429 and r1.headers["Retry-After"] == "1"
    assert r2.status_code == 200


# --- receptor de reportes (sinks) -------------------------------------------------------

AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_receptor_guarda_lotes(api):
    h = {**AUTH, "X-Ducto-Run-Id": "R1", "X-Ducto-Batch": "1"}
    r = api.post("/v1/reportes/op", json={"registros": [{"a": 1}, {"a": 2}]}, headers=h)
    assert r.status_code == 201
    assert r.json() == {"recibidos": 2}
    api.put("/v1/reportes/op", json=[{"a": 3}], headers={**AUTH, "X-Ducto-Batch": "2"})
    body = api.get("/v1/reportes/op", headers=AUTH).json()
    assert body["registros"] == [{"a": 1}, {"a": 2}, {"a": 3}]
    assert [(lote["run_id"], lote["batch"]) for lote in body["lotes"]] == [("R1", "1"), (None, "2")]


def test_receptor_otro_nombre_vacio(api):
    assert api.get("/v1/reportes/nada", headers=AUTH).json() == {"lotes": [], "registros": []}


def test_receptor_falla_n_veces(api):
    url = "/v1/reportes/f?falla=2"
    assert api.post(url, json=[{"a": 1}], headers=AUTH).status_code == 503
    assert api.post(url, json=[{"a": 1}], headers=AUTH).status_code == 503
    assert api.post(url, json=[{"a": 1}], headers=AUTH).status_code == 201


def test_receptor_falla_siempre(api):
    for _ in range(5):
        assert api.post("/v1/reportes/f?falla=-1", json=[], headers=AUTH).status_code == 503
    assert api.get("/v1/reportes/f", headers=AUTH).json()["registros"] == []


def test_receptor_rechazo_422(api):
    assert api.post("/v1/reportes/r?rechazo=1", json=[], headers=AUTH).status_code == 422


def test_receptor_sin_token_401(api):
    assert api.post("/v1/reportes/op", json=[]).status_code == 401
    assert api.get("/v1/reportes/op").status_code == 401


def test_reset_borra_reportes(api):
    api.post("/v1/reportes/op", json=[{"a": 1}], headers=AUTH)
    api.post("/v1/reset")
    assert api.get("/v1/reportes/op", headers=AUTH).json()["registros"] == []
