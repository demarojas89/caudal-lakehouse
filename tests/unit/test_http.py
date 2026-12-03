import httpx
import pytest

from ducto.errors import SourceError
from ducto.io.http import HttpClient
from ducto.secrets import EnvSecretResolver
from ducto.spec import RestConnection

SECRETS = EnvSecretResolver({"API_KEY": "k-123", "TOKEN": "t-456"})


def conn(**kw) -> RestConnection:
    data = {"kind": "connection", "name": "api", "type": "rest_api", "base_url": "http://api.x"}
    data.update(kw)
    return RestConnection.model_validate(data)


class Fake:
    """Transporte que devuelve las respuestas en orden y registra los pedidos."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request):
        self.requests.append(request)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def client(c, fake, sleeps=None, clock=None):
    return HttpClient(
        c,
        SECRETS,
        transport=httpx.MockTransport(fake),
        sleep=(sleeps.append if sleeps is not None else lambda s: None),
        clock=clock or (lambda: 0.0),
    )


def ok(body=b"{}", **kw):
    return httpx.Response(200, content=body, **kw)


API_KEY_HEADER = {
    "type": "api_key",
    "in": "header",
    "name": "X-Api-Key",
    "value": "${secret:API_KEY}",
}


def test_api_key_en_header():
    fake = Fake(ok())
    client(conn(auth=API_KEY_HEADER), fake).get("/v1/x", {"a": "1"})
    req = fake.requests[0]
    assert req.headers["X-Api-Key"] == "k-123"
    assert str(req.url) == "http://api.x/v1/x?a=1"


def test_api_key_en_query():
    fake = Fake(ok())
    auth = {**API_KEY_HEADER, "in": "query", "name": "api_key"}
    client(conn(auth=auth), fake).get("/v1/x")
    assert fake.requests[0].url.params["api_key"] == "k-123"


def test_bearer():
    fake = Fake(ok())
    client(conn(auth={"type": "bearer", "token": "${secret:TOKEN}"}), fake).get("/v1/x")
    assert fake.requests[0].headers["Authorization"] == "Bearer t-456"


def test_headers_de_la_conexion():
    fake = Fake(ok())
    client(conn(headers={"Accept": "application/json"}), fake).get("/v1/x")
    assert fake.requests[0].headers["Accept"] == "application/json"


def test_url_absoluta_se_usa_tal_cual():
    fake = Fake(ok())
    client(conn(), fake).get("http://api.x/v1/x?page=2")
    assert str(fake.requests[0].url) == "http://api.x/v1/x?page=2"


def test_reintenta_5xx_y_luego_ok():
    sleeps = []
    fake = Fake(httpx.Response(500), httpx.Response(502), ok())
    r = client(conn(), fake, sleeps).get("/v1/x")
    assert r.status_code == 200
    assert sleeps == [1.0, 2.0]


def test_backoff_tiene_tope():
    sleeps = []
    fake = Fake(httpx.Response(500), httpx.Response(500), ok())
    c = conn(retry={"max_attempts": 3, "backoff_s": 10, "max_backoff_s": 15})
    client(c, fake, sleeps).get("/v1/x")
    assert sleeps == [10.0, 15.0]


def test_429_respeta_retry_after():
    sleeps = []
    fake = Fake(httpx.Response(429, headers={"Retry-After": "7"}), ok())
    client(conn(), fake, sleeps).get("/v1/x")
    assert sleeps == [7.0]


def test_agota_reintentos():
    fake = Fake(*[httpx.Response(503)] * 5)
    with pytest.raises(SourceError, match="503.*5 intentos"):
        client(conn(), fake).get("/v1/x")


def test_4xx_no_reintenta():
    fake = Fake(httpx.Response(404, text="no existe"))
    with pytest.raises(SourceError, match="404"):
        client(conn(), fake).get("/v1/x")
    assert len(fake.requests) == 1


def test_error_de_red_reintenta():
    fake = Fake(httpx.ConnectError("caído"), ok())
    assert client(conn(), fake).get("/v1/x").status_code == 200


def test_error_de_red_persistente_nombra_la_url():
    fake = Fake(*[httpx.ConnectError("caído")] * 5)
    with pytest.raises(SourceError, match="http://api.x/v1/x"):
        client(conn(), fake).get("/v1/x")


def test_rate_limit_espera():
    sleeps = []
    t = [0.0]
    fake = Fake(ok(), ok())
    c = client(conn(rate_limit={"requests_per_second": 2}), fake, sleeps, clock=lambda: t[0])
    c.get("/v1/x")
    t[0] = 0.1
    c.get("/v1/x")
    assert sleeps == [pytest.approx(0.4)]


def test_url_redactada():
    auth = {**API_KEY_HEADER, "in": "query", "name": "api_key"}
    fake = Fake(httpx.Response(403))
    c = client(conn(auth=auth), fake)
    with pytest.raises(SourceError) as e:
        c.get("/v1/x", {"a": "1"})
    assert "k-123" not in str(e.value)
    assert "api_key=***" in str(e.value)
    assert c.redact("http://api.x/v1/x?api_key=k-123&a=1") == "http://api.x/v1/x?api_key=***&a=1"


def test_base_url_y_headers_con_env():
    fake = Fake(ok())
    c = conn(base_url="${env:API_URL}", headers={"X-Org": "${env:ORG}"})
    HttpClient(
        c,
        SECRETS,
        transport=httpx.MockTransport(fake),
        environ={"API_URL": "http://otra", "ORG": "o1"},
    ).get("/v1/x")
    assert str(fake.requests[0].url) == "http://otra/v1/x"
    assert fake.requests[0].headers["X-Org"] == "o1"


# --- send (POST/PUT) --------------------------------------------------------------------


def test_post_envia_json_y_headers():
    import json

    fake = Fake(httpx.Response(201))
    c = client(conn(auth={"type": "bearer", "token": "${secret:TOKEN}"}), fake)
    r = c.send("POST", "/v1/r", json=[{"a": 1}], headers={"X-Ducto-Batch": "1"})
    assert r.status_code == 201
    req = fake.requests[0]
    assert req.method == "POST"
    assert json.loads(req.content) == [{"a": 1}]
    assert req.headers["X-Ducto-Batch"] == "1"
    assert req.headers["Authorization"] == "Bearer t-456"


def test_put_con_params():
    fake = Fake(httpx.Response(200))
    client(conn(), fake).send("PUT", "/v1/r", params={"x": "1"}, json={})
    assert fake.requests[0].method == "PUT"
    assert fake.requests[0].url.params["x"] == "1"


def test_post_reintenta_503():
    fake = Fake(httpx.Response(503), httpx.Response(201))
    assert client(conn(), fake).send("POST", "/v1/r", json=[]).status_code == 201
    assert len(fake.requests) == 2


def test_post_422_falla_sin_reintentar():
    fake = Fake(httpx.Response(422, text="inválido"))
    with pytest.raises(SourceError, match=r"POST http://api.x/v1/r: HTTP 422: inválido"):
        client(conn(), fake).send("POST", "/v1/r", json=[])
    assert len(fake.requests) == 1


def test_error_de_post_redacta_el_secreto():
    fake = Fake(httpx.Response(400, text="token t-456 rechazado"))
    c = client(conn(auth={"type": "bearer", "token": "${secret:TOKEN}"}), fake)
    with pytest.raises(SourceError) as e:
        c.send("POST", "/v1/r", json=[])
    assert "t-456" not in str(e.value)


def test_redacta_secreto_codificado():
    secrets = EnvSecretResolver({"API_KEY": "a+b/c="})
    fake = Fake(httpx.Response(404))
    c = HttpClient(
        conn(auth={"type": "api_key", "in": "query", "name": "k", "value": "${secret:API_KEY}"}),
        secrets,
        transport=httpx.MockTransport(fake),
        sleep=lambda s: None,
    )
    with pytest.raises(SourceError) as e:
        c.get("/v1/x")
    msg = str(e.value)
    assert "a+b/c=" not in msg and "a%2Bb%2Fc%3D" not in msg
    assert "***" in msg
