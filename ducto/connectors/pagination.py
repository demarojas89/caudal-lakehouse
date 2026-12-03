"""Paginadores de `rest_api`: offset, page, cursor (en el cuerpo o en el header Link) y none."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass

from jsonpath_ng import parse as jsonpath_parse

from ducto.errors import SourceError
from ducto.io.http import HttpClient
from ducto.io.records import extract_records
from ducto.spec import Pagination

MAX_PAGES = 10_000  # tope de seguridad ante una API que nunca deja de paginar


@dataclass(frozen=True)
class Page:
    number: int
    url: str  # redactada
    body: bytes
    records: list[dict]


def _next_cursor(body: bytes, cursor_path: str) -> str | None:
    matches = jsonpath_parse(cursor_path).find(json.loads(body))
    value = matches[0].value if matches else None
    return str(value) if value not in (None, "") else None


def iter_pages(
    client: HttpClient,
    path: str,
    params: dict[str, str],
    pagination: Pagination,
    records_path: str,
) -> Iterator[Page]:
    number = 0
    url: str = path
    query: dict[str, str] | None = dict(params)
    state: dict = {"offset": 0, "page": getattr(pagination, "start_page", 1), "cursor": None}

    while True:
        number += 1
        if number > MAX_PAGES:
            raise SourceError(f"se superó el tope de {MAX_PAGES} páginas pidiendo {path}")

        request_params = dict(query) if query is not None else {}
        if pagination.type == "offset":
            request_params[pagination.offset_param] = str(state["offset"])
            request_params[pagination.limit_param] = str(pagination.page_size)
        elif pagination.type == "page":
            request_params[pagination.page_param] = str(state["page"])
            if pagination.page_size_param:
                request_params[pagination.page_size_param] = str(pagination.page_size)
        elif pagination.type == "cursor" and not pagination.link_header and state["cursor"]:
            request_params[pagination.cursor_param] = state["cursor"]

        response = client.get(url, request_params)
        body = response.content
        records = extract_records(body, records_path)
        yield Page(number, client.redact(str(response.request.url)), body, records)

        if pagination.type == "none":
            return
        if pagination.type in ("offset", "page"):
            if len(records) < pagination.page_size:
                return
            state["offset"] += pagination.page_size
            state["page"] += 1
        elif pagination.link_header:
            nxt = response.links.get("next", {}).get("url")
            if not nxt:
                return
            url, query = nxt, None  # la URL del Link ya trae su query
        else:
            state["cursor"] = _next_cursor(body, pagination.cursor_path)
            if state["cursor"] is None:
                return
