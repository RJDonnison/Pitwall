"""Publish a completed-season recap, separating retrospective replay from forward evidence."""

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path

import requests

from . import (
    accuracy,
    data,
    forecast_archive,
    optimizer,
    projections,
    public_history,
    season_archive,
)


def assets(rows):
    return tuple(
        data.Asset(
            str(r["PlayerId"]),
            r["FUllName"],
            r["PositionName"],
            str(r["TeamId"]),
            round(float(r["Value"]) * 10),
            r.get("DriverTLA", ""),
        )
        for r in rows
        if str(r["IsActive"]) == "1"
    )


def leaders(archive):
    totals, first, latest = {}, {}, {}
    for w in archive["weekends"]:
        for row in archive["fantasy"][str(w["gameday_id"])]:
            key = str(row["PlayerId"])
            if str(row["IsActive"]) != "1":
                continue
            totals[key] = totals.get(key, 0) + float(row["GamedayPoints"])
            first.setdefault(key, (float(row["Value"]), w["round"]))
            latest[key] = {
                "id": key,
                "name": row["FUllName"],
                "kind": row["PositionName"],
                "last_price": float(row["Value"]),
                "last_round": w["round"],
            }
    rows = [
        {
            **latest[key],
            "points": value,
            "first_price": first[key][0],
            "first_round": first[key][1],
            "price_change": round(latest[key]["last_price"] - first[key][0], 1),
        }
        for key, value in totals.items()
    ]
    return {
        "points": sorted(rows, key=lambda r: (-r["points"], r["name"])),
        "prices": sorted(rows, key=lambda r: (-r["price_change"], r["name"])),
    }


def best_teams(archive):
    """Independent hindsight lineups using archived gameday prices and final scores."""
    result = []
    for w in archive["weekends"]:
        rows = archive["fantasy"][str(w["gameday_id"])]
        roster = assets(rows)
        actual = data._completed_scores(rows, w["gameday_id"], w["sprint"])
        weekend = data.Weekend(
            archive["season"],
            w["round"],
            w["name"],
            w["gameday_id"],
            public_history.date(w["first_session_utc"]),
            w["sprint"],
            False,
            public_history.date(w["last_session_utc"]),
        )
        estimates = {(0, a.id): projections.Estimate(*actual[a.id]) for a in roster}
        lineup = optimizer.optimize(roster, [weekend], estimates, budget=1000)[0]
        result.append(
            {
                "round": w["round"],
                "name": w["name"],
                "sprint": w["sprint"],
                "budget": 1000,
                "cost": lineup.cost,
                "points": lineup.expected_points,
                "boost_id": lineup.boost.id,
                "selections": [
                    {
                        **asdict(a),
                        "points": estimates[0, a.id].total,
                        "scored_points": estimates[0, a.id].total
                        * (2 if a.id == lineup.boost.id else 1),
                    }
                    for a in (*lineup.drivers, *lineup.constructors)
                ],
            }
        )
    return result


def replay(document, archive, now, estimator=projections.estimate_assets):
    """Re-run the pre-weekend model using each round's strictly earlier evidence."""
    events, missing = [], []
    model = {
        "telemetry": False,
        "risk": True,
        "weather": "excluded from retrospective replay",
    }
    for w in archive["weekends"]:
        cutoff = public_history.date(w["first_session_utc"])
        rows = archive["fantasy"][str(w["gameday_id"])]
        roster = assets(rows)
        weekend = data.Weekend(
            archive["season"],
            w["round"],
            w["name"],
            w["gameday_id"],
            cutoff,
            w["sprint"],
            False,
            public_history.date(w["last_session_utc"]),
        )
        try:
            predicted = estimator(roster, [weekend], use_telemetry=False)
        except data.DataError as exc:
            missing.append({"round": w["round"], "reason": str(exc)})
            continue
        actual = data._completed_scores(rows, w["gameday_id"], w["sprint"])
        events.append(
            {
                "season": archive["season"],
                "round": w["round"],
                "sprint": w["sprint"],
                "assets": [asdict(a) for a in roster],
                "model": model,
                "forecasts": {
                    a.id: [
                        predicted[0, a.id].qualifying,
                        predicted[0, a.id].sprint,
                        predicted[0, a.id].race,
                    ]
                    for a in roster
                },
                "actual": actual,
                "baseline": accuracy.baseline(roster, document, cutoff, w["sprint"]),
                "generated_at": cutoff.isoformat(),
                "completed_at": w["last_session_utc"],
            }
        )
        print(f"Replayed {archive['season']}/{w['round']}", flush=True)
    report = accuracy.report(events, model, now)
    return {
        "label": "Retrospective walk-forward replay — not published forecasts",
        "method": "Current pre-weekend Fantasy model, re-fitted from strictly earlier completed results at each round. Telemetry, weather and practice adjustments excluded; historical forecast weather is unavailable. Entrants use each archived gameday roster. The replay is a model variant, not a reconstruction of forecasts actually issued.",
        "baseline": report["baseline"],
        "rounds": [e["round"] for e in events],
        "unavailable_rounds": missing,
        "groups": report["groups"],
        "history": report["history"],
    }


def standings(selected, rounds):
    result = {}
    for kind in ("driver", "constructor"):
        url = f"https://api.jolpi.ca/ergast/f1/{selected}/{kind}Standings.json"
        response = requests.get(url, timeout=40)
        response.raise_for_status()
        table = response.json()["MRData"]["StandingsTable"]
        final = table["StandingsLists"][0]
        if int(table["season"]) != selected or int(final["round"]) != rounds:
            raise data.DataError(
                "Championship standings are not final for the archived season"
            )
        result[kind] = [
            {
                "position": int(r["position"]),
                "points": float(r["points"]),
                "wins": int(r["wins"]),
                "name": f"{r['Driver']['givenName']} {r['Driver']['familyName']}"
                if kind == "driver"
                else r["Constructor"]["name"],
            }
            for r in final[f"{kind.title()}Standings"]
        ]
    return result


def build(document, archive, championships, now, estimator=projections.estimate_assets):
    participants = {
        a.id: asdict(a)
        for w in archive["weekends"]
        for a in assets(archive["fantasy"][str(w["gameday_id"])])
    }
    results = []
    for record in archive["racing"]:

        def winner(kind):
            rows = [r for r in record["sessions"].get(kind, []) if r["position"] == 1]
            return rows[0]["tla"] if len(rows) == 1 else None

        results.append(
            {"round": record["round"], "winner": winner("R"), "pole": winner("Q")}
        )
    forward = [
        {
            "round": e["round"],
            "generated_at": e["generated_at"],
            "completed_at": e["completed_at"],
            "model": accuracy.identity(e["model"]),
            "groups": accuracy.report([e], e["model"], now)["groups"],
            "history": accuracy.report([e], e["model"], now)["history"],
        }
        for e in archive["settlements"]
    ]
    return {
        "schema": 1,
        "assets": list(participants.values()),
        "season": archive["season"],
        "generated_at": now.isoformat(),
        "sources": archive["sources"] + ["https://api.jolpi.ca/ergast/f1/"],
        "coverage": archive["coverage"],
        "championships": championships,
        "results": results,
        "fantasy": leaders(archive),
        "best_teams": best_teams(archive),
        "replay": replay(document, archive, now, estimator),
        "forward": {
            "label": "Real first-publication forward forecasts",
            "sample_size": len(forward),
            "unsettled_rounds": sorted(
                {f["round"] for f in archive["forecasts"]}
                - {e["round"] for e in forward}
            ),
            "events": forward,
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--history", type=Path, default=public_history.DEFAULT)
    parser.add_argument("--directory", type=Path, default=season_archive.DEFAULT)
    args = parser.parse_args(argv)
    archive = json.loads((args.directory / f"{args.season}.json").read_text())
    if archive["schema"] != 1 or archive["season"] != args.season:
        raise data.DataError("Wrong season archive")
    now = datetime.now(timezone.utc)
    championships = standings(args.season, len(archive["weekends"]))
    with public_history.repository(args.history) as document:
        document.update(
            fantasy=archive["fantasy"],
            fantasy_events=archive["fantasy_events"],
            fantasy_calendar={"season": args.season, "weekends": archive["weekends"]},
            racing=[r for r in document["racing"] if r["season"] != args.season]
            + archive["racing"],
        )
        result = build(document, archive, championships, now)
    forecast_archive.save(result, args.directory / f"{args.season}-recap.json")
    print(
        f"Published {args.season} recap: {len(result['replay']['rounds'])} replay rounds; {result['forward']['sample_size']} forward forecasts"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
