"""Prune unused public history and first forecasts without downloading inputs."""

import argparse
from pathlib import Path

from . import forecast_archive, public_history, season as game_season


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int)
    parser.add_argument("--history", type=Path, default=public_history.DEFAULT)
    parser.add_argument("--forecasts", type=Path, default=forecast_archive.DEFAULT)
    args = parser.parse_args(argv)
    args.season = args.season or game_season.resolve(history=args.history)
    archive = forecast_archive.load(args.forecasts)
    with public_history.repository(args.history, update=True) as document:
        removed = public_history.prune(document, args.season)
    count = forecast_archive.prune(archive, args.season)
    if count:
        forecast_archive.save(archive, args.forecasts)
    print(
        f"Retaining {args.season - 2} onward; removed history rows: {removed}; forecasts: {count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
