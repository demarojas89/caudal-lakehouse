import json

import httpx
import pytest

from ducto.connectors.pagination import iter_pages
from ducto.errors import SourceError
from ducto.io.http import HttpClient
from ducto.secrets import EnvSecretResolver
from ducto.spec import RestConnection, RestSource

CONN = RestConnection.model_validate(
    {"kind": "connection", "name": "api", "type": "rest_api", "base_url": "http://api.x"}
)


def pagination(**p):
    src = RestSource.model_validate(
        {
            "kind": "source",
            "name": "s",
            "type": "rest_api",
            "connection": "api",
            "request": {"path": "/x"},
            "pagination": p,
            "records_path": "$.data[*]",
            "target": {"table": "bronze.t"},
        }
    )
    return src.pagination


def run(handler, pag, params=None, path="/x", records_path="$.data[*]"):
    requests = []

    def h(req):
        requests.append(req)
        return handler(req)

    client = HttpClient(CONN, EnvSecretResolver({}), transport=httpx.MockTransport(h))
    pages = list(iter_pages(client, path, params or {}, pag, records_path))
    return pages, requests


def body(records, **extra):
    return json.dumps({"data": records, **extra}).encode()


DATA = [{"i": i} for i in range(5)]


def test_offset_pagina_hasta_pagina_corta():
    def h(req):
        off, lim = int(req.url.params["offset"]), int(req.url.params["limit"])
        return httpx.Response(200, content=body(DATA[off : off + lim]))

    pages, reqs = run(
        h, pagination(type="offset", offset_param="offset", limit_param="limit", page_size=2)
    )
    assert [len(p.records) for p in pages] == [2, 2, 1]
    assert [r.url.params["offset"] for r in reqs] == ["0", "2", "4"]
    assert [p.number for p in pages] == [1, 2, 3]


def test_offset_exacto_termina_con_pagina_vacia():
    def h(req):
        off = int(req.url.params["offset"])
        return httpx.Response(200, content=body(DATA[:4][off : off + 2]))

    pages, _ = run(
        h, pagination(type="offset", offset_param="offset", limit_param="limit", page_size=2)
    )
    assert [len(p.records) for p in pages] == [2, 2, 0]


def test_page_empieza_en_start_page():
    def h(req):
        page = int(req.url.params["page"])
        assert req.url.params["per_page"] == "2"
        return httpx.Response(200, content=body(DATA[page * 2 : page * 2 + 2]))

    pages, reqs = run(
        h,
        pagination(
            type="page", page_param="page", page_size_param="per_page", page_size=2, start_page=0
        ),
    )
    assert [r.url.params["page"] for r in reqs] == ["0", "1", "2"]
    assert sum(len(p.records) for p in pages) == 5


def test_cursor_en_body():
    cursors = {None: ("a", DATA[:2]), "a": ("b", DATA[2:4]), "b": (None, DATA[4:])}

    def h(req):
        nxt, recs = cursors[req.url.params.get("cursor")]
        return httpx.Response(200, content=body(recs, next=nxt))

    pages, reqs = run(h, pagination(type="cursor", cursor_param="cursor", cursor_path="$.next"))
    assert sum(len(p.records) for p in pages) == 5
    assert len(reqs) == 3


def test_link_header():
    def h(req):
        page = int(req.url.params.get("page", "1"))
        headers = {"Link": f'<http://api.x/x?page={page + 1}>; rel="next"'} if page < 3 else {}
        return httpx.Response(200, content=body([{"p": page}]), headers=headers)

    pages, reqs = run(h, pagination(type="cursor", link_header=True))
    assert [p.records[0]["p"] for p in pages] == [1, 2, 3]
    assert str(reqs[1].url) == "http://api.x/x?page=2"


def test_none_un_pedido():
    pages, reqs = run(lambda req: httpx.Response(200, content=body(DATA)), pagination(type="none"))
    assert len(reqs) == 1 and len(pages[0].records) == 5


def test_params_se_mantienen_en_cada_pagina():
    def h(req):
        assert req.url.params["desde"] == "2024-01-01"
        return httpx.Response(200, content=body([]))

    run(
        h,
        pagination(type="offset", offset_param="o", limit_param="l", page_size=2),
        params={"desde": "2024-01-01"},
    )


def test_tope_de_paginas(monkeypatch):
    import ducto.connectors.pagination as pag

    monkeypatch.setattr(pag, "MAX_PAGES", 3)

    def h(req):
        return httpx.Response(200, content=body([{"i": 1}], next="otra"))

    with pytest.raises(SourceError, match="páginas"):
        run(h, pagination(type="cursor", cursor_param="cursor", cursor_path="$.next"))
