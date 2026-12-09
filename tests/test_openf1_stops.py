"""OpenF1 stationary-stop refresh: a live-session 401 must not lose the history refresh."""

from datetime import datetime, timezone

import pytest
import requests

from f1fantasy import racing_data


class Response:
    def __init__(self, status_code, rows=None):
        self.status_code = status_code
        self.rows = rows if rows is not None else []

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error")

    def json(self):
        return self.rows


def document():
    archived = {
        "season": 2025,
        "round": 1,
        "end": "2025-03-16T06:00:00+00:00",
        "session_key": 1,
        "source": "https://openf1.org/docs/#pit",
        "stops": [],
    }
    return {
        "racing": [
            {
                "season": 2025,
                "round": 2,
                "end": "2025-03-23T08:00:00+00:00",
                "race_start_utc": "2025-03-23T06:00:00+00:00",
            }
        ],
        "stationary_stops": [archived],
    }, archived


def test_openf1_401_keeps_the_archive_and_retries_next_run(monkeypatch, capsys):
    monkeypatch.setattr(racing_data.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(racing_data.requests, "get", lambda *a, **k: Response(401))
    doc, archived = document()
    racing_data.refresh_stops(doc, datetime(2026, 11, 27, tzinfo=timezone.utc))
    assert doc["stationary_stops"] == [archived]
    output = capsys.readouterr().out
    assert "401" in output and "retried on the next refresh" in output


def test_other_openf1_failures_still_fail_the_refresh(monkeypatch):
    monkeypatch.setattr(racing_data.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(racing_data.requests, "get", lambda *a, **k: Response(500))
    doc, _ = document()
    with pytest.raises(requests.HTTPError):
        racing_data.refresh_stops(doc, datetime(2026, 11, 27, tzinfo=timezone.utc))


def test_openf1_stops_are_still_archived_when_available(monkeypatch):
    monkeypatch.setattr(racing_data.time, "sleep", lambda seconds: None)
    session = {
        "session_key": 2,
        "date_start": "2025-03-23T06:00:00+00:00",
        "date_end": "2025-03-23T08:00:00+00:00",
    }
    answers = {
        "sessions": [session],
        "drivers": [{"driver_number": 1, "team_name": "A", "name_acronym": "AAA"}],
        "pit": [
            {
                "driver_number": 1,
                "stop_duration": 2.4,
                "date": "2025-03-23T06:30:00+00:00",
                "lap_number": 20,
            }
        ],
    }
    monkeypatch.setattr(
        racing_data.requests,
        "get",
        lambda url, **k: Response(200, answers[url.rsplit("/", 1)[1]]),
    )
    doc, archived = document()
    racing_data.refresh_stops(doc, datetime(2026, 11, 27, tzinfo=timezone.utc))
    assert [r["round"] for r in doc["stationary_stops"]] == [1, 2]
    assert doc["stationary_stops"][0] == archived
    assert doc["stationary_stops"][1]["stops"][0]["seconds"] == 2.4
