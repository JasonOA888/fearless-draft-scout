"""Command line: build the draft cache, run the backtest, or serve the board."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from functools import lru_cache

from .data import cache_dir, data_dir


@lru_cache(maxsize=1)
def load(data: str | None = None, cache: str | None = None):
    from .extract import build_draft_cache
    from .model import build_model
    from .scout import Scout

    ddir = data_dir(data)
    drafts = cache_dir(cache) / "drafts.csv"
    if not drafts.exists():
        print(f"Extracting drafts from {ddir} (first run only)...", file=sys.stderr)
        build_draft_cache(ddir, drafts)
    return Scout(build_model(ddir, drafts))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fearless-scout")
    parser.add_argument("--data", help="GRID data clone (default: $STL_DATA_DIR or ../stl-hackathon-2026-grid-starter)")
    parser.add_argument("--cache", help="directory for derived data (default: .cache, git-ignored)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="re-extract every draft from the feeds")
    sub.add_parser("audit", help="check which events played hard Fearless")
    ev = sub.add_parser("evaluate", help="leak-free backtest of pick prediction")
    ev.add_argument("-k", type=int, default=10)
    ev.add_argument("--since", default="2025-04-01", help="first game to score (YYYY-MM-DD)")
    ev.add_argument("--until", help="score games before this date (YYYY-MM-DD)")
    sc = sub.add_parser("scout", help="print a team profile as JSON")
    sc.add_argument("team", help="team name or id")
    sv = sub.add_parser("serve", help="run the local web app")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8090)
    args = parser.parse_args(argv)

    if args.cmd == "build":
        from .extract import build_draft_cache

        n = build_draft_cache(data_dir(args.data), cache_dir(args.cache) / "drafts.csv")
        print(f"{n} draft actions written to {cache_dir(args.cache) / 'drafts.csv'}")
        return 0

    scout = load(args.data, args.cache)
    if args.cmd == "audit":
        from .evaluate import fearless_audit

        print(json.dumps(fearless_audit(scout), indent=2))
    elif args.cmd == "evaluate":
        from .evaluate import backtest

        def day(value):
            return datetime.fromisoformat(value + "T00:00:00+00:00") if value else None

        print(json.dumps(backtest(scout, k=args.k, since=day(args.since), until=day(args.until)), indent=2))
    elif args.cmd == "scout":
        team = resolve_team(scout, args.team)
        print(json.dumps(scout.team_profile(team), indent=2))
    elif args.cmd == "serve":
        from .server import serve

        serve(scout, args.host, args.port)
    return 0


def resolve_team(scout, query: str) -> str:
    teams = scout.model.teams
    if query in teams:
        return query
    matches = [t for t, name in teams.items() if name.lower() == query.lower()] or [
        t for t, name in teams.items() if query.lower() in name.lower()
    ]
    if not matches:
        raise SystemExit(f"No team matches {query!r}")
    return max(matches, key=lambda t: len(scout.model.team_games(t)))


if __name__ == "__main__":
    raise SystemExit(main())
