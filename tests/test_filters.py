from app.services import matches_priority, matches_status


def test_matches_status():
    issue = {"id": 1, "title": "Test", "status": "OPEN"}

    assert matches_status(issue, None) is True
    assert matches_status(issue, "OPEN") is True
    assert matches_status(issue, "CLOSED") is False


def test_matches_priority():
    issue = {"priority": "High"}
    assert matches_priority(issue, None) is True
    assert matches_priority(issue, "High") is True
    assert matches_priority(issue, "high") is False
    assert issue == {"priority": "High"}

    issue_without_priority = {"priority": None}
    assert matches_priority(issue_without_priority, None) is True
    assert matches_priority(issue_without_priority, "High") is False
    assert issue_without_priority == {"priority": None}