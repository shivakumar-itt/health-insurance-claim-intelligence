"""HTTP tests for cases, policies and the analysis endpoints: the real services run on in-memory
fakes (tests/unit/services/harness.py), so only the HTTP layer and wiring are new here."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from http import HTTPStatus

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_upload_limits
from app.container import (
    get_case_service,
    get_chat_service,
    get_consistency_service,
    get_postclaim_service,
    get_preclaim_service,
)
from app.core.settings import Settings
from app.domain.enums import DocumentType
from app.main import create_app
from app.services.consistency_service import ConsistencyService
from app.services.uploads import PDF_CONTENT_TYPE
from tests.unit.services.harness import CHAT_LIMITS, LIMITS, Harness, pdf, policy_pages

PRECLAIM_DETAILS = {
    "treatment": "Appendix removal",
    "plannedDate": "2024-06-15",
    "estimatedCost": "100000",
    "preExistingCondition": False,
}


@pytest.fixture
def harness() -> Harness:
    return Harness()


@pytest.fixture
def client(settings: Settings, harness: Harness) -> Iterator[TestClient]:
    app = create_app(settings)
    app.dependency_overrides[get_case_service] = harness.cases
    app.dependency_overrides[get_chat_service] = harness.chat
    app.dependency_overrides[get_preclaim_service] = harness.preclaim
    app.dependency_overrides[get_postclaim_service] = harness.postclaim
    app.dependency_overrides[get_consistency_service] = lambda: ConsistencyService(
        harness.parser, harness.toolkit(), LIMITS
    )
    app.dependency_overrides[get_upload_limits] = lambda: LIMITS
    with TestClient(app) as test_client:
        yield test_client


def _policy_file(harness: Harness) -> tuple[str, bytes, str]:
    data = harness.parser.register(pdf("api policy"), *policy_pages())
    return ("policy.pdf", data, PDF_CONTENT_TYPE)


def _claim_form(harness: Harness) -> tuple[str, bytes, str]:
    data = harness.parser.register(pdf("api claim"), "Claim form. Patient: Test Person Alpha.")
    return ("claim.pdf", data, PDF_CONTENT_TYPE)


def _preclaim(
    client: TestClient, settings: Settings, harness: Harness, **form: str
) -> httpx.Response:
    files = [("policy", _policy_file(harness)), ("documents", _claim_form(harness))]
    data = {"details": json.dumps(PRECLAIM_DETAILS), "documentTypes": "CLAIM_FORM", **form}
    response: httpx.Response = client.post(
        f"{settings.api_prefix}/preclaim", files=files, data=data
    )
    return response


def test_preclaim_creates_an_analysed_case(
    client: TestClient, settings: Settings, harness: Harness
) -> None:
    response = _preclaim(client, settings, harness)
    assert response.status_code == HTTPStatus.CREATED, response.text
    body = response.json()
    assert body["status"] == "ANALYSED"
    assert body["result"] == "LIKELY"
    assert [d["documentType"] for d in body["documents"]] == ["POLICY", "CLAIM_FORM"]
    report = body["report"]
    assert report["result"] == "LIKELY"
    assert report["findings"][0]["sources"][0]["kind"] == "POLICY"
    assert "rulesVersion" in report

    case_id = body["id"]
    listed = client.get(f"{settings.api_prefix}/cases").json()
    assert [item["id"] for item in listed] == [case_id]
    fetched = client.get(f"{settings.api_prefix}/cases/{case_id}").json()
    assert fetched["report"] == report


def test_preclaim_details_are_validated(
    client: TestClient, settings: Settings, harness: Harness
) -> None:
    files = [("policy", _policy_file(harness))]
    bad = {"details": json.dumps({"treatment": "", "stayDays": -1, "unexpected": 1})}
    response = client.post(f"{settings.api_prefix}/preclaim", files=files, data=bad)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    body = response.json()
    assert body["code"] == "INVALID_INPUT"
    locations = {tuple(d["location"]) for d in body["details"]}
    assert ("body", "details", "treatment") in locations
    assert ("body", "details", "unexpected") in locations
    assert not harness.repository.cases


def test_document_types_must_match_documents(
    client: TestClient, settings: Settings, harness: Harness
) -> None:
    files = [("policy", _policy_file(harness)), ("documents", _claim_form(harness))]
    data = {"details": json.dumps(PRECLAIM_DETAILS)}
    response = client.post(f"{settings.api_prefix}/preclaim", files=files, data=data)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert response.json()["code"] == "INVALID_INPUT"


def test_non_pdf_and_oversized_uploads(
    client: TestClient, settings: Settings, harness: Harness
) -> None:
    data = {"details": json.dumps(PRECLAIM_DETAILS)}
    text_file = [("policy", ("p.txt", b"hello", "text/plain"))]
    response = client.post(f"{settings.api_prefix}/preclaim", files=text_file, data=data)
    assert response.status_code == HTTPStatus.UNSUPPORTED_MEDIA_TYPE
    big = [("policy", ("p.pdf", b"%PDF-" + b"x" * LIMITS.max_file_bytes, PDF_CONTENT_TYPE))]
    response = client.post(f"{settings.api_prefix}/preclaim", files=big, data=data)
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert not harness.repository.cases


def test_too_many_files(client: TestClient, settings: Settings, harness: Harness) -> None:
    claim = _claim_form(harness)
    count = LIMITS.max_files
    files = [("policy", _policy_file(harness))] + [("documents", claim)] * count
    data = {"details": json.dumps(PRECLAIM_DETAILS), "documentTypes": ["CLAIM_FORM"] * count}
    response = client.post(f"{settings.api_prefix}/preclaim", files=files, data=data)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_create_attach_and_delete_case(
    client: TestClient, settings: Settings, harness: Harness
) -> None:
    prefix = settings.api_prefix
    created = client.post(f"{prefix}/cases", json={"stage": "PRE_CLAIM"})
    assert created.status_code == HTTPStatus.CREATED
    case_id = created.json()["id"]
    assert created.json()["status"] == "CREATED"
    assert created.json()["report"] is None

    analysed = _preclaim(client, settings, harness, caseId=case_id)
    assert analysed.status_code == HTTPStatus.CREATED, analysed.text
    assert analysed.json()["id"] == case_id
    again = _preclaim(client, settings, harness, caseId=case_id)
    assert again.status_code == HTTPStatus.CONFLICT

    assert client.delete(f"{prefix}/cases/{case_id}").status_code == HTTPStatus.NO_CONTENT
    assert client.get(f"{prefix}/cases/{case_id}").status_code == HTTPStatus.NOT_FOUND
    assert client.delete(f"{prefix}/cases/{case_id}").status_code == HTTPStatus.NOT_FOUND


def test_unknown_case_id_and_bad_stage(client: TestClient, settings: Settings) -> None:
    prefix = settings.api_prefix
    assert client.get(f"{prefix}/cases/{uuid.uuid4()}").status_code == HTTPStatus.NOT_FOUND
    assert client.get(f"{prefix}/cases/not-a-uuid").status_code == (HTTPStatus.UNPROCESSABLE_ENTITY)
    response = client.post(f"{prefix}/cases", json={"stage": "SOMETHING"})
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_policies_list(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_prefix}/policies")
    assert response.status_code == HTTPStatus.OK
    assert response.json() == []


def test_postclaim_requires_a_rejection_letter(
    client: TestClient, settings: Settings, harness: Harness
) -> None:
    files = [("policy", _policy_file(harness)), ("documents", _claim_form(harness))]
    data = {"documentTypes": "CLAIM_FORM"}
    response = client.post(f"{settings.api_prefix}/postclaim", files=files, data=data)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert "rejection letter" in response.json()["message"]


def test_consistency_compares_without_storing(
    client: TestClient, settings: Settings, harness: Harness
) -> None:
    other = harness.parser.register(pdf("api other"), "Bill. Patient: Test Person Alpha.")
    files = [
        ("policy", _policy_file(harness)),
        ("documents", _claim_form(harness)),
        ("documents", ("bill.pdf", other, PDF_CONTENT_TYPE)),
    ]
    data = {"documentTypes": [DocumentType.CLAIM_FORM.value, DocumentType.HOSPITAL_BILL.value]}
    response = client.post(f"{settings.api_prefix}/consistency", files=files, data=data)
    assert response.status_code == HTTPStatus.OK, response.text
    body = response.json()
    assert [d["documentType"] for d in body["documents"]] == ["CLAIM_FORM", "HOSPITAL_BILL"]
    names = next(r for r in body["report"]["results"] if r["field"] == "PATIENT_NAME")
    assert names["status"] == "CONSISTENT"
    assert len(names["values"]) == 3  # policy schedule, claim form, bill
    assert not harness.repository.cases
    assert not harness.storage.files


def test_chat_answers_stores_and_lists_messages(
    client: TestClient, settings: Settings, harness: Harness
) -> None:
    case_id = _preclaim(client, settings, harness).json()["id"]
    url = f"{settings.api_prefix}/cases/{case_id}/chat"
    empty = client.get(url)
    assert empty.status_code == HTTPStatus.OK
    assert empty.json() == {"messages": [], "questionMaxChars": CHAT_LIMITS.question_max_chars}

    harness.ai.chat = lambda _: {
        "kind": "ANSWERED",
        "answer": "The waiting period check is settled.",
        "citations": [{"ref": "F1", "quote": None}],
    }
    asked = client.post(url, json={"question": "Is the waiting period over?"})
    assert asked.status_code == HTTPStatus.CREATED, asked.text
    body = asked.json()
    assert (body["outcome"], body["answer"]) == ("ANSWERED", "The waiting period check is settled.")
    assert body["sources"][0]["documentType"] == "POLICY"
    assert client.get(url).json()["messages"] == [body]


def test_chat_errors(client: TestClient, settings: Settings) -> None:
    prefix = settings.api_prefix
    unknown = f"{prefix}/cases/{uuid.uuid4()}/chat"
    assert client.get(unknown).status_code == HTTPStatus.NOT_FOUND
    assert client.post(unknown, json={"question": "Why?"}).status_code == HTTPStatus.NOT_FOUND

    case_id = client.post(f"{prefix}/cases", json={"stage": "PRE_CLAIM"}).json()["id"]
    url = f"{prefix}/cases/{case_id}/chat"
    assert client.post(url, json={"question": "Why?"}).status_code == HTTPStatus.CONFLICT
    for body in ({"question": "  "}, {"question": "x" * 201}, {}, {"question": "Why?", "x": 1}):
        assert client.post(url, json=body).status_code == HTTPStatus.UNPROCESSABLE_ENTITY, body
