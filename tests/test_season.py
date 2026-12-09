from datetime import datetime, timezone
import json

import pytest

from f1fantasy import data, season, web_data

NOW = datetime(2027, 1, 1, 0, 17, tzinfo=timezone.utc)


def fixture(year, start, end):
    return {
        "Season": year,
        "IsPostponed": 0,
        "GamedayId": year,
        "MeetingNumber": 1,
        "MeetingName": "Example",
        "GDIsLocked": 0,
        "SessionName": "Race",
        "SessionStartDateISO8601": start,
        "SessionEndDateISO8601": end,
    }


@pytest.mark.parametrize("years, expected", [([2026], 2026), ([2026, 2027], 2027)])
def test_rollover_follows_published_calendar(monkeypatch, years, expected):
    rows = [fixture(y, f"{y}-03-01T12:00:00Z", f"{y}-03-01T14:00:00Z") for y in years]
    monkeypatch.setattr(data, "_get_json", lambda _: {"fixtures": rows})
    assert season.resolve(now=NOW) == expected


def test_earliest_unfinished_weekend_wins_across_year_boundary(monkeypatch):
    rows = [
        fixture(2026, "2026-12-31T23:00:00Z", "2027-01-01T01:00:00Z"),
        fixture(2027, "2027-03-01T12:00:00Z", "2027-03-01T14:00:00Z"),
    ]
    monkeypatch.setattr(data, "_get_json", lambda _: {"fixtures": rows})
    assert season.resolve(now=NOW) == 2026


def test_offline_uses_coverage_without_wall_clock_fallback(monkeypatch, tmp_path):
    def offline(_):
        raise data.DataError("offline")

    monkeypatch.setattr(data, "_get_json", offline)
    path = tmp_path / "history.json"
    path.write_text(json.dumps({"coverage": {"season": 2026}}))
    assert season.resolve(now=NOW, history=path) == 2026
    path.unlink()
    with pytest.raises(data.DataError, match="Cannot resolve"):
        season.resolve(now=NOW, history=path)


@pytest.mark.parametrize("published", [True, False])
def test_offseason_is_not_a_forecast_error(monkeypatch, tmp_path, published):
    rows = (
        [fixture(2026, "2026-12-01T12:00:00Z", "2026-12-01T14:00:00Z")]
        if published
        else []
    )
    monkeypatch.setattr(data, "season_weekends", lambda _: data._weekends(rows, 2026))
    out = web_data.produce(
        2026, now=NOW, previous=None, history=None, archive_path=tmp_path / "a"
    )
    assert out["status"] == (
        "season_complete" if published else "calendar_not_published"
    )
    assert out["publication_state"]["mode"] == "offseason"
    assert "normally" not in out["publication_state"]["label"]
