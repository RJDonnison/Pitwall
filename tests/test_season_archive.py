from datetime import datetime, timedelta, timezone
import json

import pytest

from f1fantasy import data, season_archive

NOW = datetime(2027, 1, 1, 0, 17, tzinfo=timezone.utc)


def inputs():
    weekend = data.Weekend(
        2026,
        1,
        "Final race",
        1,
        NOW - timedelta(days=5),
        False,
        True,
        NOW - timedelta(days=3),
    )
    rows = [
        {
            "PlayerId": str(i),
            "IsActive": 1,
            "PositionName": "DRIVER",
            "QualifyingPoints": 1,
            "SprintPoints": 0,
            "RacePoints": 3,
            "GamedayPoints": 4,
            "Value": 5,
        }
        for i in range(30)
    ]
    return {
        "coverage": {"season": 2026},
        "fantasy_events": {"1": weekend.last_session.isoformat()},
        "fantasy": {"1": rows},
        "racing": [],
    }, [weekend]


def test_complete_scores_survive_rollover_but_missing_archive_blocks_it(tmp_path):
    document, weekends = inputs()
    with pytest.raises(data.DataError, match="Archive season 2026"):
        season_archive.require_previous(document, 2027, tmp_path)
    result = season_archive.build(document, {"forecasts": []}, weekends, NOW)
    assert result["coverage"]["missing_racing_rounds"] == [1]
    assert result["fantasy"] == document["fantasy"]
    path = tmp_path / "2026.json"
    path.write_text(json.dumps(result))
    season_archive.require_previous(document, 2027, tmp_path)
    damaged = json.loads(path.read_text())
    damaged["fantasy"]["1"][0]["Value"] = 6
    path.write_text(json.dumps(damaged))
    with pytest.raises(data.DataError, match="scores differ"):
        season_archive.require_previous(document, 2027, tmp_path)


def test_unfinished_or_unverified_season_cannot_be_archived():
    document, weekends = inputs()
    with pytest.raises(data.DataError, match="completed season"):
        season_archive.build(
            document, {"forecasts": []}, weekends, weekends[0].first_session
        )
    del document["fantasy"]["1"]
    with pytest.raises(data.DataError, match="missing completed"):
        season_archive.build(document, {"forecasts": []}, weekends, NOW)
