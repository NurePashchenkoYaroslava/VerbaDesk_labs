import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def test_t01_create_issue(client):
    response = client.post(
        "/issues",
        headers={"X-User-Id": "2"},
        json={
            "title": "  Translate contract  ",
            "description": "  Translate it to English.  ",
        },
    )

    assert response.status_code == 201
    assert response.json()["title"] == "Translate contract"
    assert response.json()["description"] == "Translate it to English."
    assert response.json()["status"] == "OPEN"
    assert response.json()["priority"] is None
    assert response.json()["assignee_id"] is None
    assert response.json()["author_id"] == 2
    assert response.json()["created_at"].endswith("Z")


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "Translate contract"},
        {"title": "Translate contract", "description": ""},
        {"title": "Translate contract", "description": "   "},
        {"title": "  ", "description": "A description"},
        {
            "title": "Translate contract",
            "description": "A description",
            "author_id": 3,
        },
    ],
)
def test_t02_create_issue_rejects_invalid_data(client, payload):
    response = client.post(
        "/issues",
        headers={"X-User-Id": "1"},
        json=payload,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("title", "expected_status", "expected_title"),
    [
        ("ab", 422, None),
        ("abc", 201, "abc"),
        ("a" * 120, 201, "a" * 120),
        ("a" * 121, 422, None),
        ("  abc  ", 201, "abc"),
    ],
)
def test_t02_title_length_boundaries(
    client, title, expected_status, expected_title
):
    response = client.post(
        "/issues",
        headers={"X-User-Id": "1"},
        json={"title": title, "description": "  Valid description  "},
    )

    assert response.status_code == expected_status
    if expected_status == 201:
        assert response.json()["title"] == expected_title
        assert response.json()["description"] == "Valid description"


def test_t03_list_and_get_issue(client):
    created_issues = [
        client.post(
            "/issues",
            headers={"X-User-Id": "1"},
            json={"title": title, "description": description},
        )
        for title, description in [
            ("Translate contract", "Translate it."),
            ("Translate letter", "Translate this too."),
        ]
    ]
    assert all(response.status_code == 201 for response in created_issues)
    expected_issues = [response.json() for response in created_issues]
    expected_issues.sort(key=lambda issue: (issue["created_at"], issue["id"]))

    listed = client.get("/issues", headers={"X-User-Id": "3"})

    assert listed.status_code == 200
    assert listed.json() == expected_issues
    assert len(listed.json()) == 2

    issue_id = expected_issues[0]["id"]
    detail = client.get(f"/issues/{issue_id}", headers={"X-User-Id": "2"})
    assert detail.status_code == 200
    assert detail.json() == expected_issues[0]

    missing = client.get("/issues/999", headers={"X-User-Id": "1"})
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Translation request with id 999 not found"


@pytest.mark.parametrize(
    ("method", "path", "json_body"),
    [
        ("GET", "/health", None),
        ("GET", "/users", None),
        ("POST", "/issues", {"title": "Valid title", "description": "Valid description"}),
        ("GET", "/issues", None),
        ("GET", "/issues/1", None),
    ],
)
@pytest.mark.parametrize("headers", [{}, {"X-User-Id": "99"}, {"X-User-Id": "abc"}])
def test_auth_rejects_missing_or_invalid_user_id(
    client, method, path, json_body, headers
):
    response = client.request(method, path, headers=headers, json=json_body)

    assert response.status_code == 401
    assert response.json()["detail"] == (
        "Unauthorized: X-User-Id header missing or invalid"
    )


def test_t13_data_persists_after_restart(tmp_path):
    db_path = str(tmp_path / "test_db.sqlite")
    app1 = create_app(db_path)
    with TestClient(app1) as client1:
        created = client1.post(
            "/issues",
            headers={"X-User-Id": "3"},
            json={
                "title": "  Persistent request  ",
                "description": "  Preserve every field.  ",
            },
        )
    app1.state.db.close()

    app2 = create_app(db_path)
    try:
        with TestClient(app2) as client2:
            retrieved = client2.get(
                f"/issues/{created.json()['id']}",
                headers={"X-User-Id": "1"},
            )
    finally:
        app2.state.db.close()

    assert created.status_code == 201
    assert retrieved.status_code == 200
    assert retrieved.json() == created.json()
