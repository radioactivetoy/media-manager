from __future__ import annotations

import time

import httpx

from .base import ProviderError

USER_AGENT = "mediamgr/0.1 (+self-hosted media sorter)"


class HttpMixin:
    timeout = 20.0

    def _client(self) -> httpx.Client:
        if getattr(self, "_http", None) is None:
            self._http = httpx.Client(timeout=self.timeout, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
        return self._http

    def _get_json(self, url: str, params: dict | None = None, headers: dict | None = None, allow_404=False):
        for attempt in range(3):
            try:
                r = self._client().get(url, params=params, headers=headers)
            except httpx.HTTPError as e:
                raise ProviderError(f"{self.name}: cannot reach {url}: {e}") from e
            if r.status_code == 429:  # rate limited: back off and retry
                time.sleep(float(r.headers.get("Retry-After", 2 * (attempt + 1))))
                continue
            if r.status_code == 404 and allow_404:
                return None
            if r.status_code == 401:
                raise ProviderError(f"{self.name}: API key rejected (401)")
            if r.status_code >= 400:
                raise ProviderError(f"{self.name}: HTTP {r.status_code} for {url}")
            return r.json()
        raise ProviderError(f"{self.name}: rate limited")

    def image(self, url: str) -> bytes:
        try:
            r = self._client().get(url)
            r.raise_for_status()
            return r.content
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: image download failed: {e}") from e
