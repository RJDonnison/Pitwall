"""Publish public-only F1 Predict recommendations once per race weekend.

The official questions are fetched on every publication run until a verified
recommendation exists for the round, so a round whose questions are not yet
published simply waits. That recommendation is then kept, unchanged, on the site
until the weekend's last session has finished, like the other generated data.
Only after the race is the next round fetched. A kept recommendation retains its
original fetch time and says why it was not refreshed.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from . import predict, predict_data, public_history
from .data import DataError

KEPT_REASON = (
    "Predict recommendations are produced once per race weekend and kept "
    "until the race has finished."
)
AWAITING_MESSAGE = (
    "The previous round has finished. Waiting for the next round's official questions."
)


def load_previous(path):
    """The last published Predict file, or None when there is not a readable one."""
    try:
        previous = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    return previous if isinstance(previous, dict) else None


def weekend_end(publication):
    """When the published round's last session ends, or None when unknown."""
    try:
        return predict_data.utc(publication["last_session_utc"])
    except (KeyError, TypeError, DataError):
        return None


def keepable(previous, season, now):
    """A verified recommendation whose race weekend has not finished yet."""
    if (
        not isinstance(previous, dict)
        or previous.get("status") != "ready"
        or previous.get("season") != season
        or not isinstance(previous.get("recommendation"), dict)
        or not isinstance(previous.get("questions"), list)
    ):
        return False
    end = weekend_end(previous)
    return end is not None and now < end


def carry_forward(previous, now):
    """Re-publish the weekend's recommendation, truthfully labelled.

    ``fetched_at`` is left alone so the page shows when the official questions
    were really read; only ``publication_state`` says why nothing was refreshed.
    """
    carried = dict(previous)
    carried["publication_state"] = {
        "mode": "carried_forward",
        "reason": KEPT_REASON,
        "last_updated": previous.get("fetched_at"),
        "checked_at": now.isoformat(),
    }
    return carried


def build(season, *, telemetry=True, previous=None, now=None):
    """Keep Predict availability independent from Fantasy's market/publication."""
    checked = now or datetime.now(timezone.utc)
    if keepable(previous, season, checked):
        return carry_forward(previous, checked)
    try:
        snapshot = predict_data.fetch(season)
        if checked >= predict_data.utc(snapshot["last_session_utc"]):
            # The feed still shows the finished round; the next one is not open.
            return {
                "schema_version": 1,
                "status": "unavailable",
                "fetched_at": checked.isoformat(),
                "message": AWAITING_MESSAGE,
                "publication_state": {
                    "mode": "awaiting_next_round",
                    "last_updated": checked.isoformat(),
                },
            }
        publication = {
            "schema_version": 1,
            "status": "ready",
            "source": predict_data.BASE,
            "season": season,
            "gameday_id": snapshot["gameday_id"],
            "race_id": snapshot["race_id"],
            "fetched_at": snapshot["fetched_at"],
            "first_session_utc": snapshot["first_session_utc"],
            "last_session_utc": snapshot["last_session_utc"],
            "deadline_utc": snapshot["deadline_utc"],
            "deadline_authority": snapshot["deadline_authority"],
            "locked": snapshot["locked"],
            "question_fingerprint": predict_data.fingerprint(snapshot),
            "questions": snapshot["questions"],
            "simulations": 4000,
            "seed": 2026,
            "telemetry": telemetry,
            "recommendation": None,
            "publication_state": {
                "mode": "live",
                "last_updated": snapshot["fetched_at"],
            },
        }
        if snapshot["locked"] or checked >= predict_data.utc(
            snapshot["first_session_utc"]
        ):
            publication.update(
                status="locked",
                message="Recommendations are pre-weekend only. This official round is locked or has already started.",
            )
        else:
            publication["recommendation"] = predict.recommend(
                snapshot, use_telemetry=telemetry, risk_profiles=True
            )
        return publication
    except (DataError, OSError, ValueError) as exc:
        return {
            "schema_version": 1,
            "status": "unavailable",
            "fetched_at": checked.isoformat(),
            "message": str(exc),
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, default=datetime.now(timezone.utc).year)
    parser.add_argument("--output", type=Path, default=Path("web/public/predict.json"))
    parser.add_argument("--history", type=Path, default=public_history.DEFAULT)
    parser.add_argument(
        "--previous",
        type=Path,
        default=Path(".f1fantasy/previous-predict.json"),
        help="last published predict.json, kept until the race weekend has finished",
    )
    parser.add_argument("--no-telemetry", action="store_true")
    args = parser.parse_args(argv)
    with public_history.repository(args.history):
        payload = build(
            args.season,
            telemetry=not args.no_telemetry,
            previous=load_previous(args.previous),
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, allow_nan=False, separators=(",", ":")) + "\n"
    )
    mode = payload.get("publication_state", {}).get("mode", payload["status"])
    print(f"Published {payload['status']} ({mode}) Predict data to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
