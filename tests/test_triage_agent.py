import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.triage import MockLLM


@pytest.fixture
def triage_agent_client_factory(tmp_path):
    apps = []

    def create_client(provider_mode="mock", provider=None):
        app = create_app(
            str(tmp_path / f"triage_agent_{len(apps)}.sqlite"),
            provider_mode=provider_mode,
            algorithm_mode="agent",
            provider=provider,
        )
        apps.append(app)
        return TestClient(app)

    yield create_client

    for app in apps:
        app.state.db.close()


def _create_issue(client, description, title="Навчальна заявка"):
    response = client.post(
        "/issues",
        headers={"X-User-Id": "1"},
        json={"title": title, "description": description},
    )
    assert response.status_code == 201
    return response.json()


def _add_comment(client, issue_id):
    response = client.post(
        f"/issues/{issue_id}/comments",
        headers={"X-User-Id": "1"},
        json={"text": "Коментар залишається без змін."},
    )
    assert response.status_code == 201


def _capture_issue_and_comments(client, issue_id):
    issue_response = client.get(
        f"/issues/{issue_id}",
        headers={"X-User-Id": "1"},
    )
    comments_response = client.get(
        f"/issues/{issue_id}/comments",
        headers={"X-User-Id": "1"},
    )
    assert issue_response.status_code == 200
    assert comments_response.status_code == 200
    return issue_response.json(), comments_response.json()


def _assert_issue_and_comments_unchanged(client, issue_id, before):
    assert _capture_issue_and_comments(client, issue_id) == before


def _finish_response():
    return json.dumps(
        {
            "action": "finish",
            "suggestion": {
                "category": "account",
                "priority": "high",
                "summary": "Користувач бачить чужі приватні заявки.",
            },
        },
        ensure_ascii=False,
    )


def test_agent_finish_uses_one_call_and_does_not_change_issue_or_comments(
    triage_agent_client_factory,
):
    provider = MockLLM(
        json.dumps(
            {
                "action": "finish",
                "suggestion": {
                    "category": "frontend",
                    "priority": "low",
                    "summary": (
                        "Колір рамки кнопки відрізняється від макета, "
                        "функції працюють."
                    ),
                },
            },
            ensure_ascii=False,
        )
    )
    client = triage_agent_client_factory(provider=provider)
    issue = _create_issue(
        client,
        (
            "Колір рамки кнопки відрізняється від макета. "
            "Кнопка та всі інші функції працюють."
        ),
    )
    _add_comment(client, issue["id"])
    before = _capture_issue_and_comments(client, issue["id"])

    response = client.post(
        f"/issues/{issue['id']}/triage",
        headers={"X-User-Id": "1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "mock"
    assert body["fallback_used"] is False
    assert body["needs_review"] is True
    assert body["retrieved_card_ids"] == []
    assert body["suggestion"] == {
        "category": "frontend",
        "priority": "low",
        "summary": (
            "Колір рамки кнопки відрізняється від макета, функції працюють."
        ),
    }
    assert len(provider.prompts) == 1
    _assert_issue_and_comments_unchanged(client, issue["id"], before)

    direct_provider = MockLLM(
        json.dumps(
            {
                "action": "finish",
                "suggestion": {
                    "category": "frontend",
                    "priority": "low",
                    "summary": (
                        "Колір рамки кнопки відрізняється від макета, "
                        "функції працюють."
                    ),
                },
            },
            ensure_ascii=False,
        )
    )
    service = client.app.state.triage_service
    service.provider = direct_provider
    result = service.triage_issue(
        issue["id"], issue["title"], issue["description"]
    )
    assert result.actions == ["finish"]
    assert result.provider_calls == 1


def test_agent_lookup_card_includes_card_text_only_in_second_prompt(
    triage_agent_client_factory,
):
    provider = MockLLM(
        '{"action":"lookup_card","card_id":"C-ACCOUNT"}',
        _finish_response(),
    )
    client = triage_agent_client_factory(provider=provider)
    issue = _create_issue(
        client,
        (
            "Після входу користувач бачить чужі приватні заявки. "
            "Порушення розмежування доступу підтверджено."
        ),
    )
    _add_comment(client, issue["id"])
    before = _capture_issue_and_comments(client, issue["id"])
    service = client.app.state.triage_service
    card_text = service.card_texts["C-ACCOUNT"]

    response = client.post(
        f"/issues/{issue['id']}/triage",
        headers={"X-User-Id": "1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["suggestion"] == {
        "category": "account",
        "priority": "high",
        "summary": "Користувач бачить чужі приватні заявки.",
    }
    assert body["source"] == "mock"
    assert body["fallback_used"] is False
    assert body["retrieved_card_ids"] == ["C-ACCOUNT"]
    assert len(provider.prompts) == 2
    assert card_text not in provider.prompts[0]
    assert "C-ACCOUNT" in provider.prompts[1]
    assert card_text in provider.prompts[1]
    _assert_issue_and_comments_unchanged(client, issue["id"], before)

    direct_provider = MockLLM(
        '{"action":"lookup_card","card_id":"C-ACCOUNT"}',
        _finish_response(),
    )
    service.provider = direct_provider
    result = service.triage_issue(
        issue["id"], issue["title"], issue["description"]
    )
    assert result.actions == ["lookup_card", "finish"]
    assert result.provider_calls == 2


def test_agent_repeated_lookup_falls_back_without_changing_issue_or_comments(
    triage_agent_client_factory,
):
    provider = MockLLM(
        '{"action":"lookup_card","card_id":"C-ACCOUNT"}',
        '{"action":"lookup_card","card_id":"C-BACKEND"}',
    )
    client = triage_agent_client_factory(provider=provider)
    issue = _create_issue(
        client,
        (
            "Після входу користувач бачить чужі приватні заявки. "
            "Порушення розмежування доступу підтверджено."
        ),
    )
    _add_comment(client, issue["id"])
    before = _capture_issue_and_comments(client, issue["id"])

    response = client.post(
        f"/issues/{issue['id']}/triage",
        headers={"X-User-Id": "1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "rule_based"
    assert body["fallback_used"] is True
    assert body["error_code"] == "invalid_output"
    assert body["retrieved_card_ids"] == ["C-ACCOUNT"]
    assert len(provider.prompts) == 2
    _assert_issue_and_comments_unchanged(client, issue["id"], before)


@pytest.mark.parametrize(
    ("responses", "error_code", "expected_calls", "retrieved_card_ids", "oversized"),
    [
        (('{"action":"delete_issue"}',), "invalid_output", 1, [], False),
        (
            ('{"action":"lookup_card","card_id":"../.env"}',),
            "invalid_output",
            1,
            [],
            False,
        ),
        (
            (
                json.dumps(
                    {
                        "action": "lookup_card",
                        "card_id": "C-ACCOUNT",
                        "extra": "unexpected",
                    }
                ),
            ),
            "invalid_output",
            1,
            [],
            False,
        ),
        (
            (
                json.dumps(
                    {
                        "action": "finish",
                        "suggestion": {
                            "category": "frontend",
                            "priority": "low",
                            "summary": "Працює.",
                        },
                        "extra": "unexpected",
                    },
                    ensure_ascii=False,
                ),
            ),
            "invalid_output",
            1,
            [],
            False,
        ),
        (
            (
                '{"action":"lookup_card","card_id":"C-ACCOUNT"}',
                TimeoutError(),
            ),
            "timeout",
            2,
            ["C-ACCOUNT"],
            False,
        ),
        (
            (
                '{"action":"lookup_card","card_id":"C-ACCOUNT"}',
                "я" * 2049,
            ),
            "invalid_output",
            2,
            ["C-ACCOUNT"],
            True,
        ),
    ],
    ids=[
        "unknown-action",
        "unknown-card-id",
        "extra-lookup-field",
        "extra-finish-field",
        "second-step-timeout",
        "second-step-oversized-utf8-response",
    ],
)
def test_invalid_agent_output_falls_back_without_changing_issue_or_comments(
    triage_agent_client_factory,
    responses,
    error_code,
    expected_calls,
    retrieved_card_ids,
    oversized,
):
    provider = MockLLM(*responses)
    client = triage_agent_client_factory(provider=provider)
    issue = _create_issue(
        client,
        (
            "Після входу користувач бачить чужі приватні заявки. "
            "Порушення розмежування доступу підтверджено."
        ),
    )
    _add_comment(client, issue["id"])
    before = _capture_issue_and_comments(client, issue["id"])

    response = client.post(
        f"/issues/{issue['id']}/triage",
        headers={"X-User-Id": "1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "rule_based"
    assert body["fallback_used"] is True
    assert body["error_code"] == error_code
    assert body["retrieved_card_ids"] == retrieved_card_ids
    assert len(provider.prompts) == expected_calls
    if oversized:
        assert len(responses[1].encode("utf-8")) > 4096
    _assert_issue_and_comments_unchanged(client, issue["id"], before)


def test_agent_disabled_provider_skips_provider_and_returns_rule_fallback(
    triage_agent_client_factory,
):
    provider = MockLLM('{"action":"finish"}')
    client = triage_agent_client_factory(
        provider_mode="disabled",
        provider=provider,
    )
    issue = _create_issue(
        client,
        (
            "Після входу користувач бачить чужі приватні заявки. "
            "Порушення розмежування доступу підтверджено."
        ),
    )
    _add_comment(client, issue["id"])
    before = _capture_issue_and_comments(client, issue["id"])

    response = client.post(
        f"/issues/{issue['id']}/triage",
        headers={"X-User-Id": "1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "rule_based"
    assert body["fallback_used"] is True
    assert body["error_code"] == "disabled"
    assert body["retrieved_card_ids"] == []
    assert provider.prompts == []
    _assert_issue_and_comments_unchanged(client, issue["id"], before)
