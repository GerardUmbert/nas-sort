"""Cliente HTTP de metadatos: caché en `cache.db`, límite de ritmo y reintentos (D-029).

Reglas:
- Ninguna petición ocurre dentro de una transacción: se lee la caché, se pide, y se guarda después
  con el escritor de `cache.db` en una transacción corta.
- Las claves de API van en `secret_params` o en cabeceras: nunca forman parte de la clave de la
  caché, de la URL guardada ni de los mensajes de error (regla 6).
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from nassort.db import Database
from nassort.services.errors import ServiceError

log = logging.getLogger(__name__)
# httpx registra cada petición con la URL completa en INFO, y la URL puede llevar `api_key`
# (regla 6): sus logs solo a partir de WARNING, que no incluyen URLs.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

SEARCH_TTL = timedelta(days=1)
DETAIL_TTL = timedelta(days=7)
NOT_FOUND_TTL = timedelta(days=1)
RETRY_STATUSES = {429, 500, 502, 503, 504}


class ProviderError(ServiceError):
    status = 502


class ProviderAuthError(ProviderError):
    pass


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class RateLimiter:
    """Cubo de fichas: como mucho `rate()` peticiones por segundo, con ráfaga de una."""

    def __init__(
        self,
        rate: Callable[[], float],
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.rate = rate
        self.clock = clock
        self.sleep = sleep
        self._next = 0.0
        self._lock = threading.Lock()  # solo estado en memoria; se duerme fuera del lock

    def acquire(self) -> None:
        interval = 1.0 / max(0.1, float(self.rate()))
        with self._lock:
            now = self.clock()
            slot = max(now, self._next)
            self._next = slot + interval
        wait = slot - now
        if wait > 0:
            self.sleep(wait)


class HttpClient:
    def __init__(
        self,
        db: Database,
        provider: str,
        base_url: str,
        *,
        limiter: RateLimiter,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_retries: int = 4,
        timeout: float = 20.0,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.db = db
        self.provider = provider
        self.base_url = base_url.rstrip("/")
        self.limiter = limiter
        self.sleep = sleep
        self.max_retries = max_retries
        self.now = now
        self.network_calls = 0
        self._client = httpx.Client(
            base_url=self.base_url,
            transport=transport,
            timeout=timeout,
            headers={"User-Agent": "nas-sort/0.1", "Accept": "application/json"},
            follow_redirects=False,
        )

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------------ caché

    def cache_url(self, path: str, params: Mapping[str, Any] | None) -> str:
        query = urlencode(sorted((k, str(v)) for k, v in (params or {}).items()))
        return f"{self.base_url}{path}" + (f"?{query}" if query else "")

    def cache_key(self, url: str) -> str:
        return hashlib.sha256(f"{self.provider} {url}".encode()).hexdigest()

    def _cached(self, key: str) -> tuple[int, Any] | None:
        row = self.db.cache.readers.read(
            lambda c: c.execute(
                "SELECT status, body, expires_at FROM http_cache WHERE key = ?", (key,)
            ).fetchone()
        )
        if row is None or (row["expires_at"] and row["expires_at"] <= _iso(self.now())):
            return None
        body = json.loads(row["body"]) if row["body"] else None
        return int(row["status"]), body

    def _store(self, key: str, url: str, status: int, body: bytes, ttl: timedelta) -> None:
        now = self.now()
        self.db.cache.writer.run(
            lambda c: c.execute(
                "INSERT INTO http_cache(key, provider, url, status, body, fetched_at, expires_at)"
                " VALUES (?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET status=excluded.status,"
                " body=excluded.body, fetched_at=excluded.fetched_at,"
                " expires_at=excluded.expires_at",
                (key, self.provider, url, status, body, _iso(now), _iso(now + ttl)),
            )
        )

    # ------------------------------------------------------------------ peticiones

    def get(
        self,
        path: str,
        params: Mapping[str, Any] | None = None,
        *,
        secret_params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        ttl: timedelta | None = DETAIL_TTL,
    ) -> Any:
        """GET con caché. Devuelve el JSON, o None si el recurso no existe (404)."""
        url = self.cache_url(path, params)
        key = self.cache_key(url)
        if ttl is not None:
            hit = self._cached(key)
            if hit is not None:
                return hit[1] if hit[0] == 200 else None
        resp = self._request("GET", path, {**(params or {}), **(secret_params or {})}, headers)
        if resp.status_code == 404:
            if ttl is not None:
                self._store(key, url, 404, b"", min(ttl, NOT_FOUND_TTL))
            return None
        data = self._json(resp)
        if ttl is not None:
            self._store(key, url, 200, resp.content, ttl)
        return data

    def post(self, path: str, body: Any, *, headers: Mapping[str, str] | None = None) -> Any:
        """POST sin caché (p. ej. login). El cuerpo nunca se registra."""
        resp = self._request("POST", path, None, headers, json_body=body)
        if resp.status_code == 404:
            raise ProviderError(f"{self.provider}: recurso no encontrado")
        return self._json(resp)

    def _json(self, resp: httpx.Response) -> Any:
        try:
            return resp.json()
        except ValueError as e:
            raise ProviderError(f"{self.provider}: respuesta no es JSON") from e

    def _request(
        self,
        method: str,
        path: str,
        params: Mapping[str, Any] | None,
        headers: Mapping[str, str] | None,
        json_body: Any = None,
    ) -> httpx.Response:
        attempt = 0
        while True:
            self.limiter.acquire()
            self.network_calls += 1
            try:
                resp = self._client.request(
                    method, path, params=params, headers=headers, json=json_body
                )
            except httpx.HTTPError as e:
                # El mensaje de httpx puede incluir la URL con la clave: solo el tipo.
                if attempt >= self.max_retries:
                    raise ProviderError(
                        f"{self.provider}: sin conexión ({type(e).__name__})"
                    ) from None
                self.sleep(min(30.0, 2.0**attempt))
                attempt += 1
                continue
            if resp.status_code in RETRY_STATUSES and attempt < self.max_retries:
                self.sleep(self._retry_after(resp, attempt))
                attempt += 1
                continue
            if resp.status_code in (401, 403):
                raise ProviderAuthError(
                    f"{self.provider}: la clave o el token no es válido o no tiene permiso"
                    f" (HTTP {resp.status_code}). Revísalo en Ajustes."
                )
            if resp.status_code >= 400 and resp.status_code != 404:
                raise ProviderError(f"{self.provider}: HTTP {resp.status_code} en {path}")
            return resp

    @staticmethod
    def _retry_after(resp: httpx.Response, attempt: int) -> float:
        value = resp.headers.get("Retry-After")
        if value:
            try:
                return max(0.0, min(60.0, float(value)))
            except ValueError:
                pass
        return min(30.0, 2.0**attempt)
