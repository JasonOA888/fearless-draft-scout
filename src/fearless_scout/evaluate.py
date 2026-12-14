"""Leak-free backtest of opponent pick prediction.

For every game, using only games played before it, we predict the champions
each team will pick and measure recall@k against what they actually picked.
Lineups are public before the draft, so the real five players are an input.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime

from . import scout as scout_module
from .scout import DEFAULT_HALF_LIFE_DAYS, Scout, locked_champions


def _popularity_rankings(scout: Scout, half_life: float) -> dict[str, list[str]]:
    """Global popularity ranking before each game, built incrementally.

    0.5 ** ((as_of - t) / h) factors into a constant times 2 ** (t / h), so the
    ranking at any moment only needs a running sum of 2 ** (t / h).
    """
    games = sorted(scout.model.games.values(), key=lambda g: g.started_at)
    if not games:
        return {}
    t0 = games[0].started_at
    running: Counter = Counter()
    out: dict[str, list[str]] = {}
    for g in games:
        out[g.game_id] = [c for c, _ in running.most_common(60)]
        w = 2 ** ((g.started_at - t0).total_seconds() / 86400.0 / half_life)
        for a in g.draft:
            if a.action == "pick":
                running[a.champion_id] += w
    return out


def backtest(
    scout: Scout,
    k: int = 10,
    since: datetime | None = None,
    half_life: float = DEFAULT_HALF_LIFE_DAYS,
    until: datetime | None = None,
) -> dict:
    model = scout.model
    popularity = _popularity_rankings(scout, scout_module.META_HALF_LIFE_DAYS)
    totals: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for g in sorted(model.games.values(), key=lambda g: g.started_at):
        if (since and g.started_at < since) or (until and g.started_at >= until):
            continue
        locked = locked_champions(model, g.series_id, g.game_number)
        bucket = "game 1" if g.game_number == 1 else "games 2+"
        for team_id, side in g.sides.items():
            actual = {a.champion_id for a in side.picks}
            if len(actual) != 5 or len(side.players) != 5:
                continue
            aware = [t["champion_id"] for t in scout.pick_threats(side.players, g.started_at, locked, half_life)][:k]
            naive = [t["champion_id"] for t in scout.pick_threats(side.players, g.started_at, set(), half_life)][:k]
            base = [c for c in popularity.get(g.game_id, []) if c not in locked][:k]
            for name, pred in (("fearless-aware", aware), ("ignores fearless", naive), ("popularity baseline", base)):
                r = len(actual & set(pred)) / 5
                totals[name][bucket].append(r)
                totals[name]["all"].append(r)
    return {
        "k": k,
        "half_life_days": half_life,
        "since": since.isoformat() if since else None,
        "until": until.isoformat() if until else None,
        "results": {
            name: {b: {"n": len(v), "recall": round(sum(v) / len(v), 3)} for b, v in sorted(buckets.items()) if v}
            for name, buckets in totals.items()
        },
    }


def fearless_audit(scout: Scout) -> dict:
    """Check, per event, whether any champion was ever repeated within a series."""
    per_event: dict[str, dict[str, int]] = defaultdict(lambda: {"later_games": 0, "repeat_games": 0})
    for s in scout.model.series.values():
        seen: set[str] = set()
        for g in s.games:
            picks = {a.champion_id for a in g.draft if a.action == "pick"}
            if g.game_number > 1 and seen:
                per_event[s.event]["later_games"] += 1
                per_event[s.event]["repeat_games"] += bool(picks & seen)
            seen |= picks
    return dict(sorted(per_event.items()))
