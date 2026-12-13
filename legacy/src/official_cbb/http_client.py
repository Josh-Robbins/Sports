from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from .settings import AppSettings


@dataclass(slots=True)
class FetchedDocument:
    url: str
    content: bytes
    content_type: str
    status_code: int


class OfficialHTTPClient:
    def __init__(self, settings: AppSettings) -> None:
        self._client = httpx.Client(
            follow_redirects=settings.http_follow_redirects,
            headers={"User-Agent": settings.user_agent},
            timeout=settings.http_timeout_seconds,
        )

    def fetch(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        follow_redirects: bool | None = None,
    ) -> FetchedDocument:
        request_kwargs: dict[str, Any] = {
            "params": params,
            "headers": headers,
        }
        if follow_redirects is not None:
            request_kwargs["follow_redirects"] = follow_redirects
        response = self._client.get(
            url,
            **request_kwargs,
        )
        response.raise_for_status()
        content_type = response.headers.get("content-type", "application/octet-stream")
        media_type = content_type.split(";", 1)[0].strip() or "application/octet-stream"
        return FetchedDocument(
            url=str(response.url),
            content=response.content,
            content_type=media_type,
            status_code=response.status_code,
        )

    def close(self) -> None:
        self._client.close()
