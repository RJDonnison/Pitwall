from datetime import datetime, timedelta, timezone
from itertools import combinations

import pytest

from f1fantasy import data, projections, public_history, season_recap


@pytest.mark.parametrize("sprint", [False, True])
def test_best_team_matches_exhaustive_budgeted_hindsight_with_one_driver_boost(sprint):
    rows = []
    prices = [25, 20, 15, 10, 8, 5, 20, 16, 10]
    points = [100, 80, 60, 40, 20, -5, 150, 130, -10]
    for i in range(30):
        kind = "DRIVER" if i < 6 or 9 <= i < 23 else "CONSTRUCTOR"
        score = points[i] if i < 9 else -1000
        rows.append(
            {
                "PlayerId": str(i),
                "IsActive": 1,
                "FUllName": f"Entry {i}",
                "TeamId": 29,
                "PositionName": kind,
                "DriverTLA": f"D{i}",
                "Value": prices[i] if i < 9 else 34,
                "QualifyingPoints": 3,
                "SprintPoints": 5 if sprint else 0,
                "RacePoints": score - 3 - (5 if sprint else 0),
                "GamedayPoints": score,
            }
        )
    archive = {
        "season": 2026,
        "fantasy": {"1": rows},
        "weekends": [
            {
                "round": 1,
                "name": "Test",
                "gameday_id": 1,
                "sprint": sprint,
                "first_session_utc": "2026-03-01T10:00:00Z",
                "last_session_utc": "2026-03-03T15:00:00Z",
            }
        ],
    }
    result = season_recap.best_teams(archive)[0]
    candidates = [
        sum(points[i] for i in (*drivers, *teams)) + max(points[i] for i in drivers)
        for drivers in combinations(range(6), 5)
        for teams in combinations(range(6, 9), 2)
        if sum(prices[i] * 10 for i in (*drivers, *teams)) <= 1000
    ]
    assert result["points"] == max(candidates)
    assert result["cost"] <= result["budget"] == 1000
    chosen = result["selections"]
    assert len(chosen) == len({a["id"] for a in chosen}) == 7
    assert sum(a["kind"] == "DRIVER" for a in chosen) == 5
    assert next(a for a in chosen if a["id"] == result["boost_id"])["kind"] == "DRIVER"
    assert sum(a["scored_points"] for a in chosen) == result["points"]
    assert result["cost"] == sum(a["price"] for a in chosen)


def test_replay_covers_each_round_and_baseline_never_uses_target_scores():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    archive = {"season": 2026, "weekends": [], "fantasy": {}, "fantasy_events": {}}
    document = {
        "fantasy": archive["fantasy"],
        "fantasy_events": archive["fantasy_events"],
        "racing": [],
    }
    for number in range(1, 24):
        first = start + timedelta(days=number * 7)
        end = first + timedelta(days=2)
        archive["weekends"].append(
            {
                "round": number,
                "name": "Race",
                "gameday_id": number,
                "first_session_utc": first.isoformat(),
                "last_session_utc": end.isoformat(),
                "sprint": False,
            }
        )
        archive["fantasy_events"][str(number)] = end.isoformat()
        archive["fantasy"][str(number)] = [
            {
                "PlayerId": str(i),
                "IsActive": 1,
                "FUllName": f"Driver {i}",
                "TeamId": 1,
                "PositionName": "DRIVER" if i < 20 else "CONSTRUCTOR",
                "QualifyingPoints": number,
                "SprintPoints": 0,
                "RacePoints": number,
                "GamedayPoints": number * 2,
                "Value": 5,
            }
            for i in range(30)
        ]
        document["racing"].append(
            {
                "season": 2026,
                "round": number,
                "end": end.isoformat(),
                "sessions": {"R": []},
            }
        )
    seen = []

    def estimator(roster, weekends, **kwargs):
        seen.append(weekends[0].first_session)
        assert kwargs == {"use_telemetry": False}
        return {(0, a.id): projections.Estimate(1, 0, 1) for a in roster}

    result = season_recap.replay(
        document, archive, start + timedelta(days=200), estimator
    )
    assert result["rounds"] == list(range(1, 24))
    assert seen == [
        public_history.date(w["first_session_utc"]) for w in archive["weekends"]
    ]
    q = [r for r in result["history"] if r["id"] == "0" and r["session"] == "Q"]
    assert [r["baseline"] for r in q[:5]] == [None, 1, 1.5, 2, 3]
    assert "not published forecasts" in result["label"]
    archive.update(
        racing=document["racing"], forecasts=[], settlements=[], sources=[], coverage={}
    )
    recap = season_recap.build(
        document, archive, {}, start + timedelta(days=200), estimator
    )
    assert len(recap["assets"]) == 30
    assert recap["assets"][0]["team_id"] == "1"
    assert recap["assets"][0]["kind"] == "DRIVER"


def test_archived_calendar_is_used_without_a_live_feed(monkeypatch, tmp_path):
    import json

    document = {
        "schema": 1,
        "events": {},
        "scores": {},
        "features": [],
        "racing": [],
        "fantasy": {},
        "fantasy_events": {},
        "fantasy_calendar": {
            "season": 2026,
            "weekends": [
                {
                    "round": 23,
                    "name": "Final",
                    "gameday_id": 23,
                    "first_session_utc": "2026-12-04T10:00:00Z",
                    "last_session_utc": "2026-12-06T15:00:00Z",
                    "sprint": False,
                }
            ],
        },
    }
    path = tmp_path / "history.json"
    path.write_text(json.dumps(document))

    def no_network(*args):
        raise AssertionError("Replay calendar must be offline")

    monkeypatch.setattr(data, "_get_json", no_network)
    with public_history.repository(path):
        assert data.season_weekends(2026)[0].round == 23
    assert json.loads(path.read_text()) == document
