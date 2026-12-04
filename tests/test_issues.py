import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def _create_issue(client, title="Translate contract", description="Translate it."):
    response = client.post(
        "/issues",
        headers={"X-User-Id": "1"},
        json={"title": title, "description": description},
    )
    assert response.status_code == 201
    return response.json()


def _create_issue_with_filters(client, title, status, priority):
    issue = _create_issue(client, title=title)
    db = client.app.state.db
    db.execute(
        "UPDATE issues SET status = ?, priority = ? WHERE id = ?",
        (status, priority, issue["id"]),
    )
    db.commit()
    return issue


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


def test_health_returns_ok_status_and_utc_timestamp(client):
    response = client.get("/health", headers={"X-User-Id": "1"})

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["timestamp"].endswith("Z")


def test_users_returns_all_three_team_members(client):
    response = client.get("/users", headers={"X-User-Id": "1"})

    assert response.status_code == 200
    assert response.json() == [
        {"id": 1, "name": "Agent A", "role": "Translator"},
        {"id": 2, "name": "Agent B", "role": "Translator"},
        {"id": 3, "name": "Team Lead", "role": "Manager"},
    ]


def test_t04_list_issues_filters_by_status_and_priority(client):
    open_high = _create_issue_with_filters(
        client, "Open high", "OPEN", "High"
    )
    in_progress_unset = _create_issue_with_filters(
        client, "In progress unset", "IN_PROGRESS", None
    )
    _create_issue_with_filters(client, "Closed low", "CLOSED", "Low")

    for params, expected_ids in (
        ({"status": "OPEN"}, [open_high["id"]]),
        ({"priority": "High"}, [open_high["id"]]),
        ({"priority": "null"}, [in_progress_unset["id"]]),
    ):
        response = client.get(
            "/issues",
            headers={"X-User-Id": "1"},
            params=params,
        )

        assert response.status_code == 200
        assert [issue["id"] for issue in response.json()] == expected_ids


def test_t05_list_issues_combines_filters_with_and(client):
    match = _create_issue_with_filters(client, "Open high", "OPEN", "High")
    _create_issue_with_filters(client, "Open normal", "OPEN", "Normal")
    _create_issue_with_filters(client, "Progress high", "IN_PROGRESS", "High")

    response = client.get(
        "/issues",
        headers={"X-User-Id": "1"},
        params={"status": "OPEN", "priority": "High"},
    )

    assert response.status_code == 200
    assert [issue["id"] for issue in response.json()] == [match["id"]]

    empty = client.get(
        "/issues",
        headers={"X-User-Id": "1"},
        params={"status": "IN_PROGRESS", "priority": "Normal"},
    )
    assert empty.status_code == 200
    assert empty.json() == []


def test_t04_list_issues_filters_by_importance_and_combines_filters(client):
    high_open = _create_issue_with_filters(
        client, "High open", "OPEN", "High"
    )
    critical_resolved = _create_issue_with_filters(
        client, "Critical resolved", "RESOLVED", "Critical"
    )
    critical_closed = _create_issue_with_filters(
        client, "Critical closed", "CLOSED", "Critical"
    )
    normal_open = _create_issue_with_filters(
        client, "Normal open", "OPEN", "Normal"
    )
    low_progress = _create_issue_with_filters(
        client, "Low in progress", "IN_PROGRESS", "Low"
    )
    unset_resolved = _create_issue_with_filters(
        client, "Unset resolved", "RESOLVED", None
    )

    for important, expected_ids in (
        (
            "true",
            [high_open["id"], critical_resolved["id"]],
        ),
        (
            "false",
            [
                critical_closed["id"],
                normal_open["id"],
                low_progress["id"],
                unset_resolved["id"],
            ],
        ),
    ):
        response = client.get(
            "/issues",
            headers={"X-User-Id": "1"},
            params={"is_important": important},
        )

        assert response.status_code == 200
        assert [issue["id"] for issue in response.json()] == expected_ids

    combined = client.get(
        "/issues",
        headers={"X-User-Id": "1"},
        params={
            "is_important": "true",
            "status": "RESOLVED",
            "priority": "Critical",
        },
    )
    assert combined.status_code == 200
    assert [issue["id"] for issue in combined.json()] == [
        critical_resolved["id"]
    ]

    excluded_closed = client.get(
        "/issues",
        headers={"X-User-Id": "1"},
        params={
            "is_important": "true",
            "status": "CLOSED",
            "priority": "Critical",
        },
    )
    assert excluded_closed.status_code == 200
    assert excluded_closed.json() == []

    other_closed = client.get(
        "/issues",
        headers={"X-User-Id": "1"},
        params={
            "is_important": "false",
            "status": "CLOSED",
            "priority": "Critical",
        },
    )
    assert other_closed.status_code == 200
    assert [issue["id"] for issue in other_closed.json()] == [
        critical_closed["id"]
    ]


@pytest.mark.parametrize(
    "params",
    [
        {"status": "UNKNOWN"},
        {"priority": "Urgent"},
        {"is_important": "maybe"},
    ],
)
def test_t06_list_issues_rejects_unknown_filter_values(client, params):
    response = client.get(
        "/issues",
        headers={"X-User-Id": "1"},
        params=params,
    )

    assert response.status_code == 422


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
        assert created.status_code == 201
        comment = client1.post(
            f"/issues/{created.json()['id']}/comments",
            headers={"X-User-Id": "2"},
            json={"text": "Persistent comment"},
        )
    app1.state.db.close()

    app2 = create_app(db_path)
    try:
        with TestClient(app2) as client2:
            retrieved = client2.get(
                f"/issues/{created.json()['id']}",
                headers={"X-User-Id": "1"},
            )
            retrieved_comments = client2.get(
                f"/issues/{created.json()['id']}/comments",
                headers={"X-User-Id": "1"},
            )
    finally:
        app2.state.db.close()

    assert comment.status_code == 201
    assert retrieved.status_code == 200
    assert retrieved.json() == created.json()
    assert retrieved_comments.status_code == 200
    assert retrieved_comments.json() == [comment.json()]


def test_t07_patch_issue_ignores_system_fields_and_empty_body(client):
    issue = _create_issue(client)
    db = client.app.state.db
    changes_before = db.total_changes

    empty_patch = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "1"},
        json={},
    )

    assert empty_patch.status_code == 200
    assert empty_patch.json() == issue
    assert db.total_changes == changes_before

    updated = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "1"},
        json={
            "id": 999,
            "created_at": "not-a-timestamp",
            "title": "Updated contract",
        },
    )

    assert updated.status_code == 200
    assert updated.json()["id"] == issue["id"]
    assert updated.json()["created_at"] == issue["created_at"]
    assert updated.json()["title"] == "Updated contract"

    for payload in ({"status": "CLOSED"}, {"unknown": "value"}):
        response = client.patch(
            f"/issues/{issue['id']}",
            headers={"X-User-Id": "1"},
            json=payload,
        )
        assert response.status_code == 422

    missing = client.patch(
        "/issues/999",
        headers={"X-User-Id": "1"},
        json={"status": "CLOSED"},
    )
    assert missing.status_code == 404


def test_t08_patch_issue_is_atomic_and_rejects_null_text(client):
    issue = _create_issue(client)
    db = client.app.state.db
    before = dict(db.execute(
        "SELECT * FROM issues WHERE id = ?", (issue["id"],)
    ).fetchone())
    changes_before = db.total_changes

    response = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "1"},
        json={"title": "Changed title", "description": ""},
    )

    assert response.status_code == 422
    assert dict(db.execute(
        "SELECT * FROM issues WHERE id = ?", (issue["id"],)
    ).fetchone()) == before
    assert db.total_changes == changes_before

    for payload in ({"title": None}, {"description": None}):
        response = client.patch(
            f"/issues/{issue['id']}",
            headers={"X-User-Id": "1"},
            json=payload,
        )
        assert response.status_code == 422


def test_t09_patch_manager_fields_require_manager_and_translator_assignee(client):
    issue = _create_issue(client)
    db = client.app.state.db
    before = dict(db.execute(
        "SELECT * FROM issues WHERE id = ?", (issue["id"],)
    ).fetchone())

    for payload in (
        {"priority": "High"},
        {"priority": "invalid"},
        {"assignee_id": 2},
    ):
        response = client.patch(
            f"/issues/{issue['id']}",
            headers={"X-User-Id": "1"},
            json=payload,
        )
        assert response.status_code == 403
        assert dict(db.execute(
            "SELECT * FROM issues WHERE id = ?", (issue["id"],)
        ).fetchone()) == before

    for assignee_id in (3, 99):
        response = client.patch(
            f"/issues/{issue['id']}",
            headers={"X-User-Id": "3"},
            json={"assignee_id": assignee_id},
        )
        assert response.status_code == 422

    invalid_assignment = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"title": "Must remain unchanged", "assignee_id": 3},
    )
    assert invalid_assignment.status_code == 422
    assert dict(db.execute(
        "SELECT * FROM issues WHERE id = ?", (issue["id"],)
    ).fetchone()) == before

    updated = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"priority": "High", "assignee_id": 2},
    )

    assert updated.status_code == 200
    assert updated.json()["priority"] == "High"
    assert updated.json()["assignee_id"] == 2

    cleared = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"priority": None, "assignee_id": None},
    )

    assert cleared.status_code == 200
    assert cleared.json()["priority"] is None
    assert cleared.json()["assignee_id"] is None


def test_t10_patch_closed_issue_returns_conflict(client):
    issue = _create_issue(client)
    assignment = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 2},
    )
    assert assignment.status_code == 200
    closed = client.patch(
        f"/issues/{issue['id']}/status",
        headers={"X-User-Id": "2"},
        json={"status": "CLOSED"},
    )
    assert closed.status_code == 200

    before = dict(client.app.state.db.execute(
        "SELECT * FROM issues WHERE id = ?", (issue["id"],)
    ).fetchone())
    changes_before = client.app.state.db.total_changes
    response = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"title": "Cannot update"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Cannot update a request in CLOSED status"
    assert dict(client.app.state.db.execute(
        "SELECT * FROM issues WHERE id = ?", (issue["id"],)
    ).fetchone()) == before
    assert client.app.state.db.total_changes == changes_before


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"id": 999, "created_at": "not-a-timestamp"},
    ],
)
def test_t10_patch_closed_issue_system_fields_are_noop(client, payload):
    issue = _create_issue(client)
    assignment = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 2},
    )
    assert assignment.status_code == 200
    closed = client.patch(
        f"/issues/{issue['id']}/status",
        headers={"X-User-Id": "2"},
        json={"status": "CLOSED"},
    )
    assert closed.status_code == 200

    db = client.app.state.db
    before = dict(
        db.execute(
            "SELECT * FROM issues WHERE id = ?", (issue["id"],)
        ).fetchone()
    )
    changes_before = db.total_changes
    response = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "1"},
        json=payload,
    )

    assert response.status_code == 200
    assert response.json() == before
    assert db.total_changes == changes_before


def test_t14_status_transitions_and_idempotency(client):
    issue = _create_issue(client)
    assigned = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 2},
    )
    assert assigned.status_code == 200

    for status in ("IN_PROGRESS", "RESOLVED", "IN_PROGRESS", "RESOLVED", "CLOSED"):
        response = client.patch(
            f"/issues/{issue['id']}/status",
            headers={"X-User-Id": "2"},
            json={"status": status},
        )
        assert response.status_code == 200
        assert response.json()["status"] == status

    db = client.app.state.db
    changes_before = db.total_changes
    repeated = client.patch(
        f"/issues/{issue['id']}/status",
        headers={"X-User-Id": "2"},
        json={"status": "CLOSED"},
    )

    assert repeated.status_code == 200
    assert repeated.json()["status"] == "CLOSED"
    assert db.total_changes == changes_before


def test_status_update_requires_current_assignee(client):
    unassigned = _create_issue(client)
    no_assignee = client.patch(
        f"/issues/{unassigned['id']}/status",
        headers={"X-User-Id": "1"},
        json={"status": "IN_PROGRESS"},
    )
    assert no_assignee.status_code == 409

    assigned = client.patch(
        f"/issues/{unassigned['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 2},
    )
    assert assigned.status_code == 200
    wrong_user = client.patch(
        f"/issues/{unassigned['id']}/status",
        headers={"X-User-Id": "1"},
        json={"status": "IN_PROGRESS"},
    )
    assert wrong_user.status_code == 409

    missing = client.patch(
        "/issues/999/status",
        headers={"X-User-Id": "1"},
        json={"status": "UNKNOWN"},
    )
    assert missing.status_code == 404


def test_status_update_rejects_invalid_body(client):
    issue = _create_issue(client)
    assigned = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 2},
    )
    assert assigned.status_code == 200

    for payload in (
        {"status": None},
        {"status": "UNKNOWN"},
        {"status": "IN_PROGRESS", "extra": True},
    ):
        response = client.patch(
            f"/issues/{issue['id']}/status",
            headers={"X-User-Id": "2"},
            json=payload,
        )
        assert response.status_code == 422


@pytest.mark.parametrize(
    ("current_status", "new_status"),
    [
        ("OPEN", "RESOLVED"),
        ("IN_PROGRESS", "OPEN"),
        ("IN_PROGRESS", "CLOSED"),
        ("RESOLVED", "OPEN"),
        ("CLOSED", "OPEN"),
    ],
)
def test_status_update_rejects_forbidden_transitions(
    client, current_status, new_status
):
    issue = _create_issue(client)
    assigned = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 2},
    )
    assert assigned.status_code == 200

    db = client.app.state.db
    db.execute(
        "UPDATE issues SET status = ? WHERE id = ?",
        (current_status, issue["id"]),
    )
    db.commit()
    before = dict(db.execute(
        "SELECT * FROM issues WHERE id = ?", (issue["id"],)
    ).fetchone())
    changes_before = db.total_changes

    response = client.patch(
        f"/issues/{issue['id']}/status",
        headers={"X-User-Id": "2"},
        json={"status": new_status},
    )

    assert response.status_code == 409
    assert dict(db.execute(
        "SELECT * FROM issues WHERE id = ?", (issue["id"],)
    ).fetchone()) == before
    assert db.total_changes == changes_before
