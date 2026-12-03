"""Cliente HTTP de los sources `rest_api`: auth, reintentos con backoff y rate limit.

Los mensajes de error nunca incluyen el secreto: la URL se redacta antes de mostrarla.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping

import httpx

from ducto.errors import SourceError
from ducto.secrets import SecretResolver, interpolate
from ducto.spec import RestConnection

_RETRYABLE = {429, 500, 502, 503, 504}
_REDACTED = "***"


class HttpClient:
    def __init__(
        self,
        conn: RestConnection,
        secrets: SecretResolver,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        environ: Mapping[str, str] | None = None,
    ):
        self._conn = conn
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None
        self._secret: str | None = None

        env = os.environ if environ is None else environ

        def resolve(value: str) -> str:
            return interpolate(value, secrets=secrets, environ=env)

        headers = {k: resolve(v) for k, v in conn.headers.items()}
        self._auth_params: dict[str, str] = {}
        auth = conn.auth
        if auth.type == "api_key":
            self._secret = resolve(auth.value)
            if auth.in_ == "header":
                headers[auth.name] = self._secret
            else:
                self._auth_params[auth.name] = self._secret
        elif auth.type == "bearer":
            self._secret = resolve(auth.token)
            headers["Authorization"] = f"Bearer {self._secret}"

        self._http = httpx.Client(
            base_url=resolve(conn.base_url),
            headers=headers,
            timeout=conn.timeout_s,
            transport=transport,
            follow_redirects=True,
        )

    def redact(self, url: str) -> str:
        return url.replace(self._secret, _REDACTED) if self._secret else url

    def _throttle(self) -> None:
        if self._conn.rate_limit is None:
            return
        interval = 1.0 / self._conn.rate_limit.requests_per_second
        now = self._clock()
        if self._last_request is not None:
            wait = interval - (now - self._last_request)
            if wait > 0:
                self._sleep(wait)
                now += wait
        self._last_request = now

    def _backoff(self, attempt: int, response: httpx.Response | None) -> float:
        if response is not None and "Retry-After" in response.headers:
            try:
                return float(response.headers["Retry-After"])
            except ValueError:
                pass
        retry = self._conn.retry
        return min(retry.backoff_s * 2 ** (attempt - 1), retry.max_backoff_s)

    def get(self, url_or_path: str, params: Mapping[str, str] | None = None) -> httpx.Response:
        """GET con reintentos ante 429, 5xx y errores de red. Otros 4xx fallan enseguida."""
        merged = {**(params or {}), **self._auth_params}
        request = self._http.build_request("GET", url_or_path, params=merged or None)
        shown = self.redact(str(request.url))
        attempts = self._conn.retry.max_attempts
        last = ""
        for attempt in range(1, attempts + 1):
            self._throttle()
            response = None
            try:
                response = self._http.send(request)
            except httpx.TransportError as e:
                last = f"{type(e).__name__}: {self.redact(str(e))}"
            else:
                if response.status_code < 400:
                    return response
                if response.status_code not in _RETRYABLE:
                    body = self.redact(response.text[:200])
                    raise SourceError(f"GET {shown}: HTTP {response.status_code}: {body}")
                last = f"HTTP {response.status_code}"
            if attempt < attempts:
                self._sleep(self._backoff(attempt, response))
        raise SourceError(f"GET {shown}: {last} tras {attempts} intentos")

    def close(self) -> None:
        self._http.close()
