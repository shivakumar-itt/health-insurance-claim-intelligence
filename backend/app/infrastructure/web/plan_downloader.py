"""Downloads insurers' public PDF documents: listed sites only, politely, within limits.

Every address, including each redirect, must be https on an allowed host. The site's robots rules
are followed, and the client says what it is. A refusal is reported, never worked around.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass
from http import HTTPStatus
from typing import Final

import httpx

from app.core.errors import (
    ExternalServiceError,
    FileTooLargeError,
    InvalidInputError,
    UnsupportedFileTypeError,
)
from app.infrastructure.web.robots import is_allowed

logger = logging.getLogger(__name__)

SECURE_SCHEME: Final = "https"
ROBOTS_PATH: Final = "/robots.txt"
PDF_SIGNATURE: Final = b"%PDF-"


@dataclass(frozen=True, slots=True)
class DownloadLimits:
    client_name: str
    timeout_seconds: float
    max_bytes: int
    max_redirects: int


class PlanDownloader:
    def __init__(
        self, http_client: httpx.Client, allowed_hosts: Collection[str], limits: DownloadLimits
    ) -> None:
        self._http = http_client
        self._hosts = allowed_hosts
        self._limits = limits
        self._robots: dict[str, str | None] = {}  # per host; None: rules could not be read

    def fetch(self, url: str) -> bytes:
        address = httpx.URL(url)
        for _ in range(self._limits.max_redirects + 1):
            self._check_address(address)
            self._check_robots(address)
            status, location, data = self._get(address)
            if location is None:
                break
            address = address.join(location)
        else:
            msg = "The site redirected too many times"
            raise ExternalServiceError(msg)
        if status != HTTPStatus.OK:
            msg = f"{address.host} answered with status {status}"
            raise ExternalServiceError(msg)
        if not data.startswith(PDF_SIGNATURE):
            msg = f"The file from {address.host} is not a PDF"
            raise UnsupportedFileTypeError(msg)
        return data

    def _check_address(self, address: httpx.URL) -> None:
        if address.scheme != SECURE_SCHEME or address.host not in self._hosts:
            msg = f"{address.host} is not an allowed https site for plan documents"
            raise InvalidInputError(msg)

    def _check_robots(self, address: httpx.URL) -> None:
        host = address.host
        if host not in self._robots:
            self._robots[host] = self._robots_text(address)
        rules = self._robots[host]
        path = address.raw_path.decode("ascii")
        if rules is None or not is_allowed(rules, self._limits.client_name, path):
            msg = f"{host} does not allow automatic downloads of this file"
            raise ExternalServiceError(msg)

    def _robots_text(self, address: httpx.URL) -> str | None:
        """The rules; "" if the site has none (4xx); None if it is failing, which means "no"."""
        status, location, data = self._get(address.copy_with(raw_path=ROBOTS_PATH.encode()))
        if status >= HTTPStatus.INTERNAL_SERVER_ERROR:
            return None
        if location is not None or status != HTTPStatus.OK:
            return ""
        return data.decode("utf-8", errors="replace")

    def _get(self, address: httpx.URL) -> tuple[int, str | None, bytes]:
        """(status, redirect target, body), reading no more than the size limit."""
        try:
            with self._http.stream(
                "GET",
                address,
                headers={"User-Agent": self._limits.client_name},
                timeout=self._limits.timeout_seconds,
                follow_redirects=False,
            ) as response:
                if response.has_redirect_location:
                    return response.status_code, response.headers["location"], b""
                body = bytearray()
                for part in response.iter_bytes():
                    body += part
                    if len(body) > self._limits.max_bytes:
                        msg = f"The file from {address.host} is larger than the limit"
                        raise FileTooLargeError(msg)
                return response.status_code, None, bytes(body)
        except httpx.HTTPError as exc:
            msg = f"{address.host} could not be reached"
            raise ExternalServiceError(msg) from exc
