import pytest

from app.services import update_issue


def _create_issue(client, title="Translate contract"):
    response = client.post(
        "/issues",
        headers={"X-User-Id": "1"},
        json={"title": title, "description": "A valid description."},
    )
    assert response.status_code == 201
    return response.json()


# [AI — змінено студентом] FR-04 / US-04, D-02: залишені пари матриці переходів; GET підтверджує статус.
@pytest.mark.parametrize(
    ("current_status", "requested_status", "expected_code"),
    [
        pytest.param("OPEN", "OPEN", 200, id="open-to-open"),
        pytest.param("OPEN", "CLOSED", 200, id="open-to-closed"),
        pytest.param(
            "IN_PROGRESS", "IN_PROGRESS", 200, id="in-progress-to-in-progress"
        ),
        pytest.param("RESOLVED", "RESOLVED", 200, id="resolved-to-resolved"),
        pytest.param("CLOSED", "IN_PROGRESS", 409, id="closed-to-in-progress"),
        pytest.param("CLOSED", "RESOLVED", 409, id="closed-to-resolved"),
    ],
)
def test_lr3_remaining_status_transitions_are_persisted(
    client, current_status, requested_status, expected_code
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

    transition = client.patch(
        f"/issues/{issue['id']}/status",
        headers={"X-User-Id": "2"},
        json={"status": requested_status},
    )
    assert transition.status_code == expected_code

    retrieved = client.get(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "1"},
    )
    assert retrieved.status_code == 200
    expected_status = (
        requested_status if expected_code == 200 else current_status
    )
    assert retrieved.json()["status"] == expected_status


# [AI — змінено студентом] FR-01 / US-01 AC-01.1: розділено на окремі тест-кейси,
# щоб контрольна назва "Save button" виконувалася незалежно від збою на "O'Brien".
@pytest.mark.parametrize("title", ["Save button", "O'Brien"])
def test_lr3_create_and_get_preserve_titles_exactly(client, title):
    created = client.post(
        "/issues",
        headers={"X-User-Id": "1"},
        json={"title": title, "description": "A valid description."},
    )

    assert created.status_code == 201
    assert created.json()["title"] == title

    retrieved = client.get(
        f"/issues/{created.json()['id']}",
        headers={"X-User-Id": "1"},
    )
    assert retrieved.status_code == 200
    assert retrieved.json()["title"] == title


# [AI — прийнято] FR-07 / US-07 AC-07.2, D-05: невалідний assignee відхиляє весь PATCH без змін.
def test_lr3_invalid_assignee_keeps_patch_fields_unchanged(client):
    issue = _create_issue(client)
    initialized = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"priority": "Normal", "assignee_id": 1},
    )
    assert initialized.status_code == 200

    response = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"priority": "High", "assignee_id": 999},
    )
    assert response.status_code == 422

    retrieved = client.get(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "1"},
    )
    assert retrieved.status_code == 200
    assert retrieved.json()["priority"] == "Normal"
    assert retrieved.json()["assignee_id"] == 1


# [AI — змінено студентом] FR-06 / US-06 AC-06.1, D-03: коментар до CLOSED-заявки зберігається в GET.
# Прибрано дубльований фільтр із первинної AI-версії та виділено окремий сценарій коментарів.
def test_lr3_closed_issue_comment_persists_in_get(client):
    closed_issue = _create_issue(client, "Comment on closed")
    assigned = client.patch(
        f"/issues/{closed_issue['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 2},
    )
    assert assigned.status_code == 200

    closed = client.patch(
        f"/issues/{closed_issue['id']}/status",
        headers={"X-User-Id": "2"},
        json={"status": "CLOSED"},
    )
    assert closed.status_code == 200

    created_comment = client.post(
        f"/issues/{closed_issue['id']}/comments",
        headers={"X-User-Id": "1"},
        json={"text": "Comment saved on a closed request"},
    )
    assert created_comment.status_code == 201

    comments = client.get(
        f"/issues/{closed_issue['id']}/comments",
        headers={"X-User-Id": "1"},
    )
    assert comments.status_code == 200
    assert comments.json() == [created_comment.json()]


# [Власний тест — Ярослава] FR-03 / FR-05 / AC-05.2, D-05: атомарність 403 при змішаному PATCH.
def test_lr3_translator_mixed_patch_is_atomic(client):
    issue = _create_issue(client, "Initial title")

    response = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "1"},
        json={"title": "Should not be saved", "priority": "High"},
    )
    assert response.status_code == 403

    retrieved = client.get(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "1"},
    )
    assert retrieved.status_code == 200
    assert retrieved.json()["title"] == "Initial title"
    assert retrieved.json()["priority"] is None


# [Власний тест — Олександра] FR-04 / FR-05 / D-01: після перепризначення старий виконавець втрачає права на статус.
def test_lr3_reassigned_issue_revokes_old_assignee_status_rights(client):
    issue = _create_issue(client, "Reassign check")
    first_assign = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 1},
    )
    assert first_assign.status_code == 200

    reassigned = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 2},
    )
    assert reassigned.status_code == 200

    old_user_attempt = client.patch(
        f"/issues/{issue['id']}/status",
        headers={"X-User-Id": "1"},
        json={"status": "IN_PROGRESS"},
    )
    assert old_user_attempt.status_code == 409

    after_denied = client.get(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
    )
    assert after_denied.status_code == 200
    assert after_denied.json()["status"] == "OPEN"

    new_user_attempt = client.patch(
        f"/issues/{issue['id']}/status",
        headers={"X-User-Id": "2"},
        json={"status": "IN_PROGRESS"},
    )
    assert new_user_attempt.status_code == 200
    assert new_user_attempt.json()["status"] == "IN_PROGRESS"


# [Власне доповнення покриття PATCH] FR-03 / FR-07: оновлення description, межі title та не-словник у PATCH.
def test_lr3_patch_description_and_invalid_inputs(client):
    created = client.post(
        "/issues",
        headers={"X-User-Id": "1"},
        json={"title": "Initial title", "description": "Old description"},
    )
    issue_id = created.json()["id"]

    ok = client.patch(
        f"/issues/{issue_id}",
        headers={"X-User-Id": "1"},
        json={"description": "  Updated description  "},
    )
    assert ok.status_code == 200
    assert ok.json()["description"] == "Updated description"

    short_title = client.patch(
        f"/issues/{issue_id}",
        headers={"X-User-Id": "1"},
        json={"title": "ab"},
    )
    assert short_title.status_code == 422

    non_dict = client.patch(
        f"/issues/{issue_id}",
        headers={"X-User-Id": "1"},
        json=["not", "a", "dict"],
    )
    assert non_dict.status_code == 422


# [Власне доповнення покриття services.py] Прямий unit-тест update_issue для порожнього словника змін.
def test_lr3_update_issue_empty_dict_returns_unchanged_row(client):
    created = _create_issue(client, "No-op service call")
    db = client.app.state.db
    row = db.execute("SELECT * FROM issues WHERE id = ?", (created["id"],)).fetchone()
    changes_before = db.total_changes

    result = update_issue(db, row, 1, {})

    assert dict(result) == dict(row)
    assert db.total_changes == changes_before