"""Downloads stay on the listed sites, follow robots rules and respect the limits. No network."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from app.core.errors import (
    AppError,
    ExternalServiceError,
    FileTooLargeError,
    InvalidInputError,
    UnsupportedFileTypeError,
)
from app.infrastructure.web.plan_downloader import DownloadLimits, PlanDownloader
from app.infrastructure.web.robots import is_allowed

HOST = "plans.example"
URL = f"https://{HOST}/files/plan.pdf"
PDF = b"%PDF-1.7 synthetic"
LIMITS = DownloadLimits("test-client/1.0", timeout_seconds=1, max_bytes=64, max_redirects=2)
Answer = Callable[[httpx.Request], httpx.Response]


def _fetch(answer: Answer, url: str = URL) -> tuple[bytes, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        return PlanDownloader(client, {HOST}, LIMITS).fetch(url), seen


def _site(
    file: httpx.Response, robots: httpx.Response | None = None
) -> Callable[[httpx.Request], httpx.Response]:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return robots or httpx.Response(404)
        return file

    return answer


def test_downloads_a_pdf_and_says_who_it_is() -> None:
    data, seen = _fetch(_site(httpx.Response(200, content=PDF)))
    assert data == PDF
    assert [request.url.path for request in seen] == ["/robots.txt", "/files/plan.pdf"]
    assert {request.headers["user-agent"] for request in seen} == {"test-client/1.0"}


@pytest.mark.parametrize(
    "url", ["http://plans.example/a.pdf", "https://other.example/a.pdf", "https://127.0.0.1/a.pdf"]
)
def test_refuses_other_addresses_without_a_request(url: str) -> None:
    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError(request.url)

    with pytest.raises(InvalidInputError, match="not an allowed https site"):
        _fetch(never, url)


def test_refuses_a_redirect_to_another_site() -> None:
    elsewhere = httpx.Response(302, headers={"location": "https://other.example/plan.pdf"})
    with pytest.raises(InvalidInputError, match=r"other\.example"):
        _fetch(_site(elsewhere))


def test_follows_redirects_on_the_same_site_but_not_for_ever() -> None:
    def once(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/files/plan.pdf":
            return httpx.Response(301, headers={"location": "/new.pdf"})
        return httpx.Response(200 if request.url.path == "/new.pdf" else 404, content=PDF)

    assert _fetch(once)[0] == PDF
    with pytest.raises(ExternalServiceError, match="too many times"):
        _fetch(_site(httpx.Response(302, headers={"location": "/files/plan.pdf"})))


@pytest.mark.parametrize(
    ("file", "error"),
    [
        (httpx.Response(403), ExternalServiceError),
        (httpx.Response(200, content=b"<html>sign in</html>"), UnsupportedFileTypeError),
        (httpx.Response(200, content=PDF + b"x" * 64), FileTooLargeError),
    ],
)
def test_refuses_bad_answers(file: httpx.Response, error: type[AppError]) -> None:
    with pytest.raises(error):
        _fetch(_site(file))


def test_follows_robots_rules() -> None:
    file = httpx.Response(200, content=PDF)
    blocked = httpx.Response(200, text="User-agent: *\nDisallow: /files/")
    with pytest.raises(ExternalServiceError, match="does not allow"):
        _fetch(_site(file, blocked))
    with pytest.raises(ExternalServiceError, match="does not allow"):  # rules cannot be read
        _fetch(_site(file, httpx.Response(503)))


def test_network_failure_is_reported() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    with pytest.raises(ExternalServiceError, match="could not be reached"):
        _fetch(fail)


ROBOTS = """
User-agent: Googlebot
User-agent: *
Allow: /   # everything, except:
Disallow: /private/
Disallow: /*.tmp$
Allow: /private/open

User-agent: Special
Disallow: /
"""


@pytest.mark.parametrize(
    ("client", "path", "allowed"),
    [
        ("any/1.0", "/a.pdf", True),
        ("any/1.0", "/private/a.pdf", False),
        ("any/1.0", "/private/open/a.pdf", True),
        ("any/1.0", "/x/a.tmp", False),
        ("any/1.0", "/x/a.tmp.pdf", True),
        ("special/2.0", "/a.pdf", False),
    ],
)
def test_most_specific_robots_rule_wins(client: str, path: str, *, allowed: bool) -> None:
    assert is_allowed(ROBOTS, client, path) is allowed


def test_empty_robots_rules_allow() -> None:
    assert is_allowed("", "any/1.0", "/a")
    assert is_allowed("User-agent: *\nDisallow:", "any/1.0", "/a")
