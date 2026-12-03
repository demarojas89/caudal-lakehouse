"""API simulada de caudal-lakehouse: datos sintéticos con las paginaciones y autenticaciones que
las APIs reales no ofrecen (base de los tests de integración del conector rest_api).

Endpoints (25 registros cada uno, deterministas):
- GET /v1/precios   offset/limit + filtro desde/hasta; header X-Api-Key.
- GET /v1/pozos     page/per_page (base 1); Authorization: Bearer.
- GET /v1/eventos   cursor en el cuerpo (next_cursor).
- GET /v1/lecturas  header Link rel="next".
- GET /v1/inestable falla=N, clave=K: 503 las primeras N veces por clave.
- GET /v1/limitado  429 con Retry-After una vez de cada dos.
- POST|PUT /v1/reportes/{nombre}  receptor de los sinks (Bearer): guarda cada lote.
                    falla=N: 503 las primeras N veces por nombre (-1: siempre); rechazo=1: 422.
- GET /v1/reportes/{nombre}       lo recibido: {"lotes": [...], "registros": [...]}.
- POST /v1/reset    reinicia los contadores y los reportes.

Uso: uvicorn mock_api.app:create_app_from_env --factory --port 8000
"""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from datetime import date, timedelta

from fastapi import FastAPI, Header, HTTPException, Request, Response

N = 25
_PRECIOS = [
    {
        "fecha": (date(2024, 1, 1) + timedelta(days=i)).isoformat(),
        "valor": round(100 + i * 1.5, 2),
        "moneda": "USD",
        "descripcion": "Dólar estadounidense",
    }
    for i in range(N)
]
_POZOS = [
    {"id": i + 1, "nombre": f"Pozo Añelo-{i + 1}", "provincia": "Neuquén", "activo": i % 2 == 0}
    for i in range(N)
]
_EVENTOS = [{"id": i + 1, "tipo": "parada" if i % 3 else "arranque"} for i in range(N)]
_LECTURAS = [{"sensor": f"s{i % 4}", "valor": i * 0.1} for i in range(N)]


def create_app(api_key: str, token: str) -> FastAPI:
    app = FastAPI(title="caudal mock API")
    counters: Counter[str] = Counter()
    reportes: defaultdict[str, list[dict]] = defaultdict(list)

    def _check_token(authorization: str | None) -> None:
        if authorization != f"Bearer {token}":
            raise HTTPException(401, "token inválido")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/v1/reset")
    def reset():
        counters.clear()
        reportes.clear()
        return {"status": "ok"}

    @app.api_route("/v1/reportes/{nombre}", methods=["POST", "PUT"], status_code=201)
    async def recibir(
        nombre: str,
        request: Request,
        falla: int = 0,
        rechazo: int = 0,
        authorization: str | None = Header(default=None),
        x_ducto_run_id: str | None = Header(default=None),
        x_ducto_batch: str | None = Header(default=None),
    ):
        _check_token(authorization)
        counters[f"reportes:{nombre}"] += 1
        if falla < 0 or counters[f"reportes:{nombre}"] <= falla:
            raise HTTPException(503, "receptor no disponible")
        if rechazo:
            raise HTTPException(422, "lote rechazado")
        body = await request.json()
        registros = (
            body
            if isinstance(body, list)
            else next((v for v in body.values() if isinstance(v, list)), [])
        )
        reportes[nombre].append(
            {"run_id": x_ducto_run_id, "batch": x_ducto_batch, "registros": registros}
        )
        return {"recibidos": len(registros)}

    @app.get("/v1/reportes/{nombre}")
    def reportes_recibidos(nombre: str, authorization: str | None = Header(default=None)):
        _check_token(authorization)
        lotes = reportes.get(nombre, [])
        return {"lotes": lotes, "registros": [r for lote in lotes for r in lote["registros"]]}

    @app.get("/v1/precios")
    def precios(
        offset: int = 0,
        limit: int = 10,
        desde: str | None = None,
        hasta: str | None = None,
        x_api_key: str | None = Header(default=None),
    ):
        if x_api_key != api_key:
            raise HTTPException(401, "api key inválida")
        rows = [
            p
            for p in _PRECIOS
            if (not desde or p["fecha"] >= desde) and (not hasta or p["fecha"] <= hasta)
        ]
        return {"meta": {"total": len(rows)}, "data": rows[offset : offset + limit]}

    @app.get("/v1/pozos")
    def pozos(page: int = 1, per_page: int = 10, authorization: str | None = Header(default=None)):
        if authorization != f"Bearer {token}":
            raise HTTPException(401, "token inválido")
        start = (page - 1) * per_page
        return {"items": _POZOS[start : start + per_page]}

    @app.get("/v1/eventos")
    def eventos(cursor: str | None = None):
        start = int(cursor or 0)
        end = start + 10
        return {"data": _EVENTOS[start:end], "next_cursor": str(end) if end < N else None}

    @app.get("/v1/lecturas")
    def lecturas(request: Request, response: Response, page: int = 1):
        start = (page - 1) * 10
        if start + 10 < N:
            nxt = request.url.include_query_params(page=page + 1)
            response.headers["Link"] = f'<{nxt}>; rel="next"'
        return {"data": _LECTURAS[start : start + 10]}

    @app.get("/v1/inestable")
    def inestable(falla: int = 0, clave: str = "default"):
        counters[f"inestable:{clave}"] += 1
        if counters[f"inestable:{clave}"] <= falla:
            raise HTTPException(503, "no disponible")
        return {"data": [{"ok": True, "clave": clave}]}

    @app.get("/v1/limitado")
    def limitado():
        counters["limitado"] += 1
        if counters["limitado"] % 2 == 1:
            return Response(status_code=429, headers={"Retry-After": "1"})
        return {"data": [{"ok": True}]}

    return app


def create_app_from_env() -> FastAPI:
    return create_app(api_key=os.environ["MOCK_API_KEY"], token=os.environ["MOCK_API_TOKEN"])
