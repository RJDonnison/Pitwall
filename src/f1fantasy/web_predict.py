"""Publish public-only F1 Predict recommendations for the website.

The official questions are fetched once per race weekend. Every publication run
retries until they are available, then they are kept (``predict-questions.json``)
until the weekend's last session has finished. Predictions are not frozen: they
are recomputed from the kept questions on every run until the round locks. Once
the round has locked, or a refresh fails, the last completed predictions for the
weekend stay on the site until the race has finished, labelled as carried
forward with their original generation time. Only after the race is the next
round fetched.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from . import predict, predict_data, public_history, season as game_season
from .data import DataError

LOCKED_REASON = (
    "Predictions are made before the weekend starts and kept until the race has "
    "finished."
)
AWAITING_MESSAGE = (
    "The previous round has finished. Waiting for the next round's official questions."
)
SNAPSHOT_KEYS = (
    "season",
    "scope",
    "gameday_id",
    "race_id",
    "first_session_utc",
    "last_session_utc",
    "fetched_at",
    "deadline_utc",
    "deadline_authority",
    "locked",
    "questions",
    "roster",
    "fixtures",
    "season_fixtures",
)


def load_json(path):
    """A previously published JSON object, or None when there is not a readable one."""
    try:
        value = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def kept_questions(stored, season, now):
    """The weekend's official questions kept from their first fetch, or None.

    Only a verified, unlocked snapshot for this season whose race weekend has
    not finished is reused; anything else means the questions are fetched again.
    """
    try:
        snapshot = stored["snapshot"]
        if (
            stored["schema_version"] != 1
            or snapshot["season"] != season
            or snapshot["scope"] != "round"
            or snapshot["locked"]
            or not all(
                isinstance(snapshot[k], list)
                for k in ("questions", "roster", "fixtures", "season_fixtures")
            )
            or stored["question_fingerprint"] != predict_data.fingerprint(snapshot)
            or now >= predict_data.utc(snapshot["last_session_utc"])
        ):
            return None
        predict_data.utc(snapshot["first_session_utc"])
        predict_data.utc(snapshot["fetched_at"])
    except (KeyError, TypeError, ValueError, DataError):
        return None
    return snapshot


def kept_predictions(previous, snapshot):
    """The last completed predictions made from this weekend's questions."""
    try:
        ok = (
            isinstance(previous, dict)
            and previous.get("status") == "ready"
            and isinstance(previous.get("recommendation"), dict)
            and previous.get("season") == snapshot["season"]
            and previous.get("gameday_id") == snapshot["gameday_id"]
            and previous.get("question_fingerprint")
            == predict_data.fingerprint(snapshot)
        )
    except (KeyError, TypeError, ValueError):
        return None
    return previous if ok else None


def carry_forward(previous, now, reason):
    """Re-publish the last completed predictions, truthfully labelled.

    ``predictions_generated_at`` and ``fetched_at`` are left alone so the page
    shows when the numbers were really produced; only ``publication_state``
    says why they were not refreshed.
    """
    carried = dict(previous)
    carried["publication_state"] = {
        "mode": "carried_forward",
        "reason": reason,
        "last_updated": previous.get("predictions_generated_at")
        or previous.get("fetched_at"),
        "checked_at": now.isoformat(),
    }
    return carried


def started(snapshot, now):
    return bool(snapshot["locked"]) or now >= predict_data.utc(
        snapshot["first_session_utc"]
    )


def weekend(season, *, telemetry=True, previous=None, stored=None, now=None):
    """Keep Predict availability independent from Fantasy's market/publication.

    Returns ``(publication, stored)``: the publication, and the question file to
    keep for the rest of the weekend (``None`` when there is nothing to keep).
    """
    checked = now or datetime.now(timezone.utc)
    snapshot = kept_questions(stored, season, checked)
    reused = snapshot is not None
    keep = stored if reused else None
    try:
        if not reused:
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
                }, None
            if not started(snapshot, checked):
                keep = {
                    "schema_version": 1,
                    "question_fingerprint": predict_data.fingerprint(snapshot),
                    "snapshot": {k: snapshot[k] for k in SNAPSHOT_KEYS},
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
            "publication_state": {"mode": "live", "last_updated": checked.isoformat()},
        }
        if started(snapshot, checked):
            last = kept_predictions(previous, snapshot)
            if last:
                return carry_forward(last, checked, LOCKED_REASON), keep
            publication.update(
                status="locked",
                message="Recommendations are pre-weekend only. This official round is locked or has already started.",
            )
            return publication, keep
        # Reused questions are predicted afresh as of now, as a new fetch would be.
        model = dict(snapshot, fetched_at=checked.isoformat()) if reused else snapshot
        try:
            publication["recommendation"] = predict.recommend(
                model, use_telemetry=telemetry, risk_profiles=True
            )
        except (DataError, OSError, ValueError) as exc:
            last = kept_predictions(previous, snapshot)
            if last:
                return (
                    carry_forward(last, checked, f"Latest refresh unavailable: {exc}"),
                    keep,
                )
            raise
        publication["predictions_generated_at"] = checked.isoformat()
        return publication, keep
    except (DataError, OSError, ValueError) as exc:
        return {
            "schema_version": 1,
            "status": "unavailable",
            "fetched_at": checked.isoformat(),
            "message": str(exc),
        }, keep


def build(season, **kwargs):
    return weekend(season, **kwargs)[0]


def write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, allow_nan=False, separators=(",", ":")) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int)
    parser.add_argument("--output", type=Path, default=Path("web/public/predict.json"))
    parser.add_argument(
        "--questions",
        type=Path,
        default=Path("web/public/predict-questions.json"),
        help="the weekend's official questions, kept until the race has finished",
    )
    parser.add_argument("--history", type=Path, default=public_history.DEFAULT)
    parser.add_argument(
        "--previous",
        type=Path,
        default=Path(".f1fantasy/previous-predict.json"),
        help="last published predict.json, the source of the last completed predictions",
    )
    parser.add_argument(
        "--previous-questions",
        type=Path,
        default=Path(".f1fantasy/previous-predict-questions.json"),
        help="last published predict-questions.json",
    )
    parser.add_argument("--no-telemetry", action="store_true")
    args = parser.parse_args(argv)
    args.season = args.season or game_season.resolve(history=args.history)
    with public_history.repository(args.history):
        payload, keep = weekend(
            args.season,
            telemetry=not args.no_telemetry,
            previous=load_json(args.previous),
            stored=load_json(args.previous_questions),
        )
    write(args.output, payload)
    if keep is None:
        args.questions.unlink(missing_ok=True)
    else:
        write(args.questions, keep)
    mode = payload.get("publication_state", {}).get("mode", payload["status"])
    print(f"Published {payload['status']} ({mode}) Predict data to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
