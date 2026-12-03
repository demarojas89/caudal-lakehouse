import json
import math
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pyarrow as pa
import pytest

from ducto.errors import SpecError
from ducto.io.http import HttpClient
from ducto.secrets import EnvSecretResolver
from ducto.sinks import get_sink
from ducto.sinks.base import SinkContext
from ducto.sinks.rest_api import RestApiSink, to_json_records
from ducto.spec import Project, RestConnection, RestSink

CONN = RestConnection.model_validate(
    {
        "kind": "connection",
        "name": "partner",
        "type": "rest_api",
        "base_url": "http://partner.x",
        "auth": {"type": "bearer", "token": "${secret:TOKEN}"},
        "retry": {"max_attempts": 2, "backoff_s": 0},
    }
)


def sink(**kw) -> RestSink:
    data = {
        "kind": "sink",
        "name": "reporte",
        "type": "rest_api",
        "connection": "partner",
        "model": "gold.mart",
        "request": {"path": "/v1/reportes/x"},
        "batch_size": 2,
    }
    data.update(kw)
    return RestSink.model_validate(data)


class Receptor:
    """Transporte que responde según `status(n_pedido)` y registra los pedidos."""

    def __init__(self, status=lambda n: 201):
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, request):
        self.requests.append(request)
        return httpx.Response(self.status(len(self.requests)))

    def bodies(self):
        return [json.loads(r.content) for r in self.requests]


def publicar(spec, batches, receptor):
    ctx = SinkContext(
        run_id="R1",
        run_date=date(2026, 12, 3),
        project=Project(root=Path("."), connections={"partner": CONN}),
        profile=None,
        store=None,
    )
    s = RestApiSink(
        client_factory=lambda conn, ctx: HttpClient(
            conn,
            EnvSecretResolver({"TOKEN": "tok"}),
            transport=httpx.MockTransport(receptor),
            sleep=lambda s: None,
        )
    )
    return s.publish(spec, batches, ctx)


def lotes(n: int, size: int = 2) -> list[pa.RecordBatch]:
    t = pa.table({"id": list(range(1, n + 1))})
    return t.to_batches(max_chunksize=size)


def test_registro():
    assert isinstance(get_sink("rest_api"), RestApiSink)
    with pytest.raises(SpecError, match="no hay sink"):
        get_sink("nada")


def test_envia_en_lotes():
    rec = Receptor()
    r = publicar(sink(), lotes(5), rec)
    assert [len(b) for b in rec.bodies()] == [2, 2, 1]
    assert rec.bodies()[2] == [{"id": 5}]
    assert (r.rows, r.units, r.failed) == (5, 3, [])
    assert all(q.method == "POST" and q.url.path == "/v1/reportes/x" for q in rec.requests)
    assert rec.requests[0].headers["Authorization"] == "Bearer tok"


def test_records_key_envuelve():
    rec = Receptor()
    publicar(sink(records_key="registros"), lotes(1), rec)
    assert rec.bodies() == [{"registros": [{"id": 1}]}]


def test_put_y_params():
    rec = Receptor()
    publicar(sink(request={"method": "PUT", "path": "/v1/x", "params": {"a": "1"}}), lotes(1), rec)
    assert rec.requests[0].method == "PUT"
    assert rec.requests[0].url.params["a"] == "1"


def test_headers_de_lote():
    rec = Receptor()
    publicar(sink(), lotes(3), rec)
    assert [q.headers["X-Ducto-Batch"] for q in rec.requests] == ["1", "2"]
    assert {q.headers["X-Ducto-Run-Id"] for q in rec.requests} == {"R1"}


def test_serializa_fechas_decimales_y_nan():
    t = pa.table(
        {
            "mes": [date(2023, 12, 1)],
            "ts": [datetime(2023, 12, 1, 10, 30, tzinfo=UTC)],
            "monto": pa.array([Decimal("1.50")], pa.decimal128(10, 2)),
            "x": [math.nan],
            "n": pa.array([None], pa.int64()),
        }
    )
    [fila] = to_json_records(t.to_batches()[0])
    assert fila == {
        "mes": "2023-12-01",
        "ts": "2023-12-01T10:30:00+00:00",
        "monto": 1.5,
        "x": None,
        "n": None,
    }
    json.dumps(fila, allow_nan=False)


def test_lote_fallido_va_a_dead_letter_y_sigue():
    # 2 intentos por lote: los pedidos 2 y 3 son los del 2º lote.
    rec = Receptor(lambda n: 503 if n in (2, 3) else 201)
    r = publicar(sink(), lotes(5), rec)
    assert len(rec.requests) == 4
    assert (r.rows, r.units) == (3, 2)
    [dl] = r.failed
    assert (dl.sink, dl.run_id, dl.batch, dl.rows) == ("reporte", "R1", 2, 2)
    assert json.loads(dl.payload) == [{"id": 3}, {"id": 4}]
    assert "HTTP 503" in dl.error


def test_4xx_va_a_dead_letter_sin_reintentar():
    rec = Receptor(lambda n: 422)
    r = publicar(sink(), lotes(1), rec)
    assert len(rec.requests) == 1
    assert r.rows == 0
    assert "HTTP 422" in r.failed[0].error


def test_sin_lotes_no_llama():
    rec = Receptor()
    r = publicar(sink(), [], rec)
    assert rec.requests == []
    assert (r.rows, r.units, r.failed) == (0, 0, [])


def test_infinito_y_anidados_se_serializan():
    t = pa.table(
        {
            "r": [math.inf],
            "s": [-math.inf],
            "fechas": pa.array([[date(2023, 12, 1)]], pa.list_(pa.date32())),
            "st": pa.array([{"x": math.nan}], pa.struct([("x", pa.float64())])),
        }
    )
    [fila] = to_json_records(t.to_batches()[0])
    assert fila == {"r": None, "s": None, "fechas": ["2023-12-01"], "st": {"x": None}}
    json.dumps(fila, allow_nan=False)


def test_lote_que_no_se_puede_serializar_va_a_dead_letter_y_sigue(monkeypatch):
    # Una falla que no es DuctoError (p. ej. un tipo que JSON no admite) no corta la corrida
    # ni pierde los lotes que ya iban al dead letter.
    import ducto.sinks.rest_api as mod

    original = mod.to_json_records

    def roto(batch):
        if batch.column(0)[0].as_py() == 3:
            return [{"id": object()}]
        return original(batch)

    monkeypatch.setattr(mod, "to_json_records", roto)
    rec = Receptor(lambda n: 503 if n in (1, 2) else 201)
    r = publicar(sink(), lotes(5), rec)
    assert [dl.batch for dl in r.failed] == [1, 2]
    assert "TypeError" in r.failed[1].error
    assert (r.rows, r.units) == (1, 1)
