"""HTTP tests for the plan endpoints."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from http import HTTPStatus

import pytest
from fastapi.testclient import TestClient

from app.container import get_plan_catalogue_service, get_plan_chat_service
from app.core.settings import Settings
from app.main import create_app
from tests.unit.services.plan_fakes import CHART_URL, PLAN, UIN, PlanHarness


@pytest.fixture
def harness() -> PlanHarness:
    return PlanHarness()


@pytest.fixture
def client(settings: Settings, harness: PlanHarness) -> Iterator[TestClient]:
    app = create_app(settings)
    app.dependency_overrides[get_plan_catalogue_service] = harness.catalogue
    app.dependency_overrides[get_plan_chat_service] = harness.chat
    with TestClient(app, base_url=f"http://testserver{settings.api_prefix}/") as test_client:
        yield test_client


def test_no_plans_yet_is_an_empty_list(client: TestClient) -> None:
    body = client.get("plans").json()
    assert body["plans"] == []
    assert body["coverOptions"] == [500_000, 1_000_000]


def test_list_and_page(client: TestClient, harness: PlanHarness) -> None:
    harness.publish()
    (plan,) = client.get("plans").json()["plans"]
    assert plan["price"]["amount"] == 2_000
    assert plan["price"]["gstIncluded"] is False
    assert plan["waiting"]["value"] == "24 months"
    page = client.get(f"plans/{PLAN}").json()
    assert page["uins"] == [UIN]
    assert page["priceTables"][0]["rows"][0] == {
        "ageFrom": 0,
        "ageTo": 40,
        "amounts": [1_000, 2_000, None],
    }
    assert page["groups"][0]["details"][0]["facts"][0]["page"] == 2


def test_unknown_plan_is_404(client: TestClient) -> None:
    response = client.get("plans/unknown")
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json()["code"] == "NOT_FOUND"


def test_chat_about_plans(client: TestClient, harness: PlanHarness) -> None:
    harness.publish()
    url = f"chat/{uuid.uuid4()}"
    assert client.get(url).json() == {"messages": [], "questionMaxChars": 200}
    harness.chat_ai.chat = lambda _: {
        "kind": "ANSWERED",
        "answer": "Example Care costs ₹2,000 a year at age 30, without GST.",
        "citations": [{"ref": "PLAN1-PRICE1"}],
    }
    asked = client.post(url, json={"question": "What does it cost?", "planId": PLAN})
    assert asked.status_code == HTTPStatus.CREATED, asked.text
    body = asked.json()
    assert body["outcome"] == "ANSWERED"
    assert body["planSources"] == [
        {
            "planId": PLAN,
            "plan": "Example Care",
            "insurer": "Example Insurer",
            "document": "Premium chart",
            "url": CHART_URL,
            "page": 1,
        }
    ]
    assert client.get(url).json()["messages"] == [body]
    assert client.delete(url).status_code == HTTPStatus.NO_CONTENT
    assert client.get(url).json()["messages"] == []


def test_chat_refuses_bad_requests(client: TestClient) -> None:
    assert client.get("chat/not-a-code").status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    url = f"chat/{uuid.uuid4()}"
    for body in ({"question": " "}, {}, {"question": "Why?", "x": 1}):
        assert client.post(url, json=body).status_code == HTTPStatus.UNPROCESSABLE_ENTITY, body


def test_the_conversation_code_is_not_logged(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    code = str(uuid.uuid4())
    with caplog.at_level(logging.INFO, logger="app"):
        client.get(f"chat/{code}")
    ours = [r.__dict__ for r in caplog.records if r.name.startswith("app.")]  # not the test client
    assert "/chat/***" in str(ours)
    assert code not in str(ours)


def test_suggesting_plans_over_http(client: TestClient, harness: PlanHarness) -> None:
    harness.publish()
    url = f"chat/{uuid.uuid4()}"
    read = {
        "kind": "NEEDS",
        "people": [{"who": "ADULT", "age": 34}],
        "cover": "10 lakh",
        "budget": "1500 a year",
        "illness": True,
    }
    harness.chat_ai.needs = lambda _: read
    text = "Which plan should I take? I am 34, 10 lakh cover, 1500 a year, already ill"
    first = client.post(url, json={"question": text}).json()
    assert (first["outcome"], first["answer"]) == ("ASK_NEEDS", None)
    assert first["advice"]["question"] == "Any illness?"
    assert first["advice"]["people"] == [{"kind": "ADULT", "age": 34}]
    last = client.post(url, json={"question": "skip"}).json()
    assert last["outcome"] == "SUGGESTED"
    (plan,) = last["advice"]["plans"]
    assert (plan["planId"], plan["cover"], plan["prices"][0]["amount"]) == (PLAN, 1_000_000, 2_000)
    wait = next(check for check in plan["checks"] if check["rule"] == "ILLNESS_WAIT")
    assert (wait["result"], wait["words"]) == ("WATCH", "24 months")
    assert wait["source"]["page"] == 3
    assert client.get(url).json()["messages"] == [first, last]
