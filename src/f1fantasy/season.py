"""Resolve the game season from the published Fantasy calendar, never the clock."""

from datetime import datetime, timezone
import json
from pathlib import Path

from . import data, public_history


def resolve(*, now=None, history=public_history.DEFAULT):
    now = now or datetime.now(timezone.utc)
    try:
        fixtures = data._get_json("v2/schedule/raceday_en.json").get("fixtures")
    except data.DataError:
        try:
            season = json.loads(Path(history).read_text())["coverage"]["season"]
            if type(season) is not int or season <= 0:
                raise ValueError("invalid coverage season")
            return season
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise data.DataError(
                "Cannot resolve season from Fantasy or history coverage"
            ) from exc
    try:
        if not isinstance(fixtures, list) or not fixtures:
            raise ValueError("Fantasy calendar has no published seasons")
        seasons = {int(row["Season"]) for row in fixtures}
        weekends = [w for year in seasons for w in data._weekends(fixtures, year)]
        unfinished = [w for w in weekends if w.last_session >= now]
        return (
            min(unfinished, key=lambda w: w.first_session).season
            if unfinished
            else max(seasons)
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise data.DataError(f"Cannot resolve published Fantasy season: {exc}") from exc
