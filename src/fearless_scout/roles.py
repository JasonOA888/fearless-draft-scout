"""Infer each player's role (top, jungle, mid, bot, support).

GRID rosters list players in lane order for most games but not all, so the list
position alone is wrong about 20% of the time. We alternate between two
estimates until they agree:

1. champion role priors: how often each champion is played in each role;
2. the best one-to-one role assignment for every five-player lineup, scored by
   the champion priors and each player's own role history.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from itertools import permutations

ROLES = ("top", "jungle", "mid", "bot", "support")
_PERMS = list(permutations(range(5)))


def _normalise(counter: Counter, alpha: float = 0.5) -> list[float]:
    total = sum(counter.values()) + alpha * 5
    return [(counter[i] + alpha) / total for i in range(5)]


def infer_roles(lineups: list[list[tuple[str, str]]], rounds: int = 6) -> dict[str, str]:
    """`lineups` holds one list of (player_id, champion_id) per team per game, in roster order."""
    assignments = [list(range(5)) for _ in lineups]
    for _ in range(rounds):
        champ_counts: dict[str, Counter] = defaultdict(Counter)
        player_counts: dict[str, Counter] = defaultdict(Counter)
        for lineup, roles in zip(lineups, assignments):
            for (player, champ), role in zip(lineup, roles):
                champ_counts[champ][role] += 1
                player_counts[player][role] += 1
        champ_p = {c: [math.log(p) for p in _normalise(n)] for c, n in champ_counts.items()}
        player_p = {p: [math.log(x) for x in _normalise(n)] for p, n in player_counts.items()}
        changed = 0
        for i, lineup in enumerate(lineups):
            scores = [
                [champ_p[c][r] + player_p[p][r] for r in range(5)] for p, c in lineup
            ]
            best = max(_PERMS, key=lambda perm: sum(scores[k][perm[k]] for k in range(5)))
            if list(best) != assignments[i]:
                assignments[i] = list(best)
                changed += 1
        if not changed:
            break

    final: dict[str, Counter] = defaultdict(Counter)
    for lineup, roles in zip(lineups, assignments):
        for (player, _), role in zip(lineup, roles):
            final[player][role] += 1
    return {p: ROLES[n.most_common(1)[0][0]] for p, n in final.items()}
