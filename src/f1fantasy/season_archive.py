"""Freeze completed-season public scores and prices before gameday IDs are reused."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from . import data, forecast_archive, history, public_history, racing_data, season

DEFAULT = public_history.DEFAULT.parent / "season-archive"
FIELDS = (
    "PlayerId",
    "PositionName",
    "IsActive",
    "FUllName",
    "DriverTLA",
    "TeamId",
    "QualifyingPoints",
    "SprintPoints",
    "RacePoints",
    "GamedayPoints",
    "SessionWisePoints",
    "Value",
)


def require_previous(document, selected, directory):
    """An archive must actually contain the scores about to be overwritten."""
    previous = document.get("coverage", {}).get("season")
    if previous is None or previous == selected or not document.get("fantasy_events"):
        return
    path = Path(directory) / f"{previous}.json"
    try:
        archived = json.loads(path.read_text())
        if archived["schema"] != 1 or archived["season"] != previous:
            raise ValueError("wrong archive identity")
        for day, end in document["fantasy_events"].items():
            if archived["fantasy_events"].get(day) != end:
                raise ValueError(f"missing gameday {day}")
            saved = {str(row["PlayerId"]): row for row in archived["fantasy"][day]}
            for row in document["fantasy"].get(day, []):
                if any(
                    saved.get(str(row["PlayerId"]), {}).get(k) != v
                    for k, v in row.items()
                ):
                    raise ValueError(f"scores differ for gameday {day}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise data.DataError(
            f"Archive season {previous} with season_archive before rolling over to {selected}: {exc}"
        ) from exc


def build(document, forecasts, weekends, now):
    if not weekends or any(
        w.last_session is None or w.last_session >= now for w in weekends
    ):
        raise data.DataError("A published, completed season is required for an archive")
    selected = weekends[0].season
    if any(w.season != selected for w in weekends):
        raise data.DataError("Archive calendar mixes seasons")
    events = {str(w.gameday_id): w.last_session.isoformat() for w in weekends}
    fantasy = {day: document.get("fantasy", {}).get(day) for day in events}
    if any(not rows for rows in fantasy.values()):
        raise data.DataError("Archive is missing completed Fantasy scores or prices")
    for w in weekends:
        rows = fantasy[str(w.gameday_id)]
        data._completed_scores(rows, w.gameday_id, w.sprint)
        for row in rows:
            price = float(row["Value"])
            if not 3 <= price <= 34:
                raise data.DataError("Archive contains an invalid Fantasy price")
    racing = sorted(
        (r for r in document["racing"] if r["season"] == selected),
        key=lambda r: r["round"],
    )
    settlements = forecast_archive.settled(
        forecasts, {**document, "fantasy": fantasy, "fantasy_events": events}, now
    )
    return {
        "schema": 1,
        "season": selected,
        "generated_at": now.isoformat(),
        "sources": [
            "https://fantasy.formula1.com/",
            "https://docs.fastf1.dev/",
            "Pitwall immutable first-publication forecast archive",
        ],
        "weekends": [
            {
                "round": w.round,
                "name": w.name,
                "gameday_id": w.gameday_id,
                "first_session_utc": w.first_session.isoformat(),
                "last_session_utc": w.last_session.isoformat(),
                "sprint": w.sprint,
            }
            for w in weekends
        ],
        "fantasy_events": events,
        "fantasy": fantasy,
        "racing": racing,
        "forecasts": [f for f in forecasts["forecasts"] if f["season"] == selected],
        "settlements": [s for s in settlements if s["season"] == selected],
        "coverage": {
            "fantasy_gamedays": len(fantasy),
            "expected_rounds": len(weekends),
            "missing_racing_rounds": sorted(
                {w.round for w in weekends} - {r["round"] for r in racing}
            ),
            "timing_gaps": [
                {"round": r["round"], "sessions": racing_data.timing_gaps(r)}
                for r in racing
                if racing_data.timing_gaps(r)
            ],
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int)
    parser.add_argument("--history", type=Path, default=public_history.DEFAULT)
    parser.add_argument("--forecasts", type=Path, default=forecast_archive.DEFAULT)
    parser.add_argument("--directory", type=Path, default=DEFAULT)
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    selected = args.season or season.resolve(now=now, history=args.history)
    weekends = data.season_weekends(selected)
    if not weekends or any(
        w.last_session is None or w.last_session >= now for w in weekends
    ):
        raise data.DataError("Cannot snapshot an unfinished season")
    with public_history.repository(args.history) as source:
        document = {
            **source,
            "fantasy": dict(source["fantasy"]),
            "racing": list(source["racing"]),
        }
    for w in weekends:
        feed = data._get_json(f"drivers/{w.gameday_id}_en.json")
        document["fantasy"][str(w.gameday_id)] = [
            {k: row[k] for k in FIELDS if k in row} for row in feed["Value"]
        ]
    # Results can be final before lap timing is available; preserve those summaries
    # without claiming they are usable timing inputs for a model fit.
    history.configure_cache()
    for w in weekends:
        if any(
            r["season"] == selected and r["round"] == w.round
            for r in document["racing"]
        ):
            continue
        record = {
            "season": selected,
            "round": w.round,
            "end": w.last_session.isoformat(),
            "race_start_utc": next(
                (
                    start.isoformat()
                    for name, start, _ in w.sessions
                    if name.casefold() == "race"
                ),
                w.last_session.isoformat(),
            ),
            "timing_schema": None,
            "sessions": {},
            "session_context": {},
        }
        for kind in ["Q", "S", "R"] if w.sprint else ["Q", "R"]:
            session = racing_data.fastf1.get_session(selected, w.round, kind)
            session.load(laps=False, telemetry=False, weather=False, messages=False)
            if session.results is None or session.results.empty:
                raise data.DataError(
                    f"Missing final results {selected}/{w.round}/{kind}"
                )
            record["sessions"][kind], record["session_context"][kind] = (
                racing_data.extract(session, kind)
            )
        document["racing"].append(record)
    result = build(document, forecast_archive.load(args.forecasts), weekends, now)
    path = args.directory / f"{selected}.json"
    forecast_archive.save(result, path)
    print(f"Archived {selected}: {result['coverage']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
