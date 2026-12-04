from app.services import matches_status


def test_matches_status():
    issue = {"id": 1, "title": "Test", "status": "OPEN"}

    assert matches_status(issue, None) is True
    assert matches_status(issue, "OPEN") is True
    assert matches_status(issue, "CLOSED") is False