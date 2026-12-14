"""Scouting statistics and the series-aware draft board.

Every number shown to a user carries its sample size, and every list can be
recomputed "as of" a moment in time, so the backtest never sees the future.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from .model import Game, Model
from .roles import ROLES

DEFAULT_HALF_LIFE_DAYS = 45.0
META_HALF_LIFE_DAYS = 7.0
META_PSEUDO_GAMES = 32.0
FIRST_BAN_PHASE = 6  # draft sequence numbers 1-6 are the first ban phase
FIRST_PICK_PHASE_END = 12  # draft sequence numbers 7-12 are the first pick phase


def weight(when: datetime, as_of: datetime, half_life_days: float) -> float:
    age = max((as_of - when).total_seconds() / 86400.0, 0.0)
    return 0.5 ** (age / half_life_days) if half_life_days > 0 else 1.0


def smoothed_win_rate(wins: float, games: float, prior: float = 0.5, strength: float = 4.0) -> float:
    return (wins + prior * strength) / (games + strength)


def locked_champions(model: Model, series_id: str, before_game: int) -> set[str]:
    """Hard Fearless: every champion picked earlier in the series, by either team."""
    series = model.series.get(series_id)
    if not series:
        return set()
    return {
        a.champion_id
        for g in series.games
        if g.game_number < before_game
        for a in g.draft
        if a.action == "pick"
    }


@dataclass
class PoolEntry:
    champion_id: str
    games: int
    wins: int
    weight: float
    last_played: datetime

    def as_dict(self, model: Model) -> dict:
        return {
            "champion_id": self.champion_id,
            "champion": model.champions.get(self.champion_id, self.champion_id),
            "games": self.games,
            "wins": self.wins,
            "weight": round(self.weight, 3),
            "last_played": self.last_played.date().isoformat(),
        }


class Scout:
    def __init__(self, model: Model):
        self.model = model
        self._player_history: dict[str, list[tuple[datetime, str, bool]]] = defaultdict(list)
        for g in model.games.values():
            for side in g.sides.values():
                for player, champ in side.players.items():
                    self._player_history[player].append((g.started_at, champ, side.won))
        for hist in self._player_history.values():
            hist.sort()
        self._build_meta_index()

    def _build_meta_index(self) -> None:
        """Snapshot recency-weighted champion counts per role before every game.

        0.5 ** ((as_of - t) / h) is a constant times 2 ** (t / h), and the
        constant cancels when normalising, so running sums are enough.
        """
        games = sorted(self.model.games.values(), key=lambda g: g.started_at)
        self._meta_times = [g.started_at for g in games]
        self._meta_t0 = games[0].started_at if games else datetime.now(timezone.utc)
        running: dict[str, Counter] = defaultdict(Counter)
        self._meta_snapshots: list[dict[str, dict[str, float]]] = []
        for g in games:
            self._meta_snapshots.append({r: dict(c) for r, c in running.items()})
            w = 2 ** ((g.started_at - self._meta_t0).total_seconds() / 86400.0 / META_HALF_LIFE_DAYS)
            for side in g.sides.values():
                for player, champ in side.players.items():
                    role = self.model.player_roles.get(player)
                    if role:
                        running[role][champ] += w
        self._meta_final = {r: dict(c) for r, c in running.items()}

    def role_meta(self, role: str, as_of: datetime) -> dict[str, float]:
        """Share of the role's recent games played on each champion, before `as_of`."""
        i = bisect_left(self._meta_times, as_of)
        snap = self._meta_snapshots[i] if i < len(self._meta_snapshots) else self._meta_final
        counts = snap.get(role, {})
        total = sum(counts.values()) or 1.0
        return {c: v / total for c, v in counts.items()}

    # ---- pools -------------------------------------------------------------

    def player_pool(
        self, player_id: str, as_of: datetime, half_life: float = DEFAULT_HALF_LIFE_DAYS
    ) -> list[PoolEntry]:
        stats: dict[str, PoolEntry] = {}
        for when, champ, won in self._player_history.get(player_id, []):
            if when >= as_of:
                break
            e = stats.setdefault(champ, PoolEntry(champ, 0, 0, 0.0, when))
            e.games += 1
            e.wins += int(won)
            e.weight += weight(when, as_of, half_life)
            e.last_played = max(e.last_played, when)
        return sorted(stats.values(), key=lambda e: (-e.weight, -e.games))

    def roster(self, team_id: str, as_of: datetime) -> list[str]:
        games = [g for g in self.model.team_games(team_id) if g.started_at < as_of]
        if not games:
            return []
        order = {r: i for i, r in enumerate(ROLES)}
        ids = list(games[-1].sides[team_id].players)
        return sorted(ids, key=lambda p: order.get(self.model.player_roles.get(p, ""), 9))

    # ---- predictions -------------------------------------------------------

    def player_distribution(
        self,
        player_id: str,
        as_of: datetime,
        unavailable: set[str],
        half_life: float = DEFAULT_HALF_LIFE_DAYS,
    ) -> tuple[dict[str, float], dict[str, PoolEntry]]:
        """P(player picks champion): personal history smoothed toward the role meta."""
        pool = {e.champion_id: e for e in self.player_pool(player_id, as_of, half_life)}
        meta = self.role_meta(self.model.player_roles.get(player_id, ""), as_of)
        scores: dict[str, float] = {}
        for champ in set(pool) | set(meta):
            if champ in unavailable:
                continue
            personal = pool[champ].weight if champ in pool else 0.0
            scores[champ] = personal + META_PSEUDO_GAMES * meta.get(champ, 0.0)
        total = sum(scores.values()) or 1.0
        return {c: v / total for c, v in scores.items()}, pool

    def pick_threats(
        self,
        players: Iterable[str],
        as_of: datetime,
        unavailable: set[str],
        half_life: float = DEFAULT_HALF_LIFE_DAYS,
    ) -> list[dict]:
        """Rank champions by the expected number of picks from these players, with evidence."""
        expected: Counter = Counter()
        best: dict[str, tuple[float, str, PoolEntry | None]] = {}
        for player in players:
            dist, pool = self.player_distribution(player, as_of, unavailable, half_life)
            for champ, p in dist.items():
                expected[champ] += p
                if champ not in best or p > best[champ][0]:
                    best[champ] = (p, player, pool.get(champ))
        out = []
        for champ, score in expected.most_common():
            p, player, entry = best[champ]
            row = (
                entry.as_dict(self.model)
                if entry
                else {"champion_id": champ, "champion": self.model.champions.get(champ, champ),
                      "games": 0, "wins": 0, "weight": 0.0, "last_played": None}
            )
            out.append(
                {
                    **row,
                    "player_id": player,
                    "player": self.model.players.get(player, player),
                    "role": self.model.player_roles.get(player, ""),
                    "probability": round(p, 3),
                    "score": round(score, 3),
                    "evidence": "personal" if entry else "role meta",
                }
            )
        return out

    def popularity(
        self, as_of: datetime, unavailable: set[str], half_life: float = DEFAULT_HALF_LIFE_DAYS
    ) -> list[str]:
        """Baseline: recency-weighted pick popularity across all teams."""
        w: Counter = Counter()
        for g in self.model.games.values():
            if g.started_at >= as_of:
                continue
            wt = weight(g.started_at, as_of, half_life)
            for a in g.draft:
                if a.action == "pick" and a.champion_id not in unavailable:
                    w[a.champion_id] += wt
        return [c for c, _ in w.most_common()]

    # ---- team profile ------------------------------------------------------

    def _first_phase_priorities(self, team_id: str, games: list[Game]) -> dict:
        """Count first-phase bans and picks by side in the supplied games."""
        m = self.model
        side_games: Counter = Counter()
        counts = {
            side: {phase: Counter() for phase in ("bans", "picks")}
            for side in ("blue", "red")
        }
        first_seq = {
            side: {phase: {} for phase in ("bans", "picks")}
            for side in ("blue", "red")
        }
        for game in games:
            side = game.sides[team_id].side
            side_games[side] += 1
            for action in sorted(game.draft, key=lambda a: a.seq):
                if action.team_id != team_id:
                    continue
                if action.action == "ban" and action.seq <= FIRST_BAN_PHASE:
                    phase = "bans"
                elif action.action == "pick" and FIRST_BAN_PHASE < action.seq <= FIRST_PICK_PHASE_END:
                    phase = "picks"
                else:
                    continue
                counts[side][phase][action.champion_id] += 1
                first_seq[side][phase].setdefault(action.champion_id, action.seq)

        priorities = {}
        for side in ("blue", "red"):
            side_n = side_games[side]
            phase_rows = {}
            for phase in ("bans", "picks"):
                rows = [
                    {
                        "champion_id": champion,
                        "champion": m.champions.get(champion, champion),
                        "count": count,
                        "games": side_n,
                        "share": round(count / side_n, 3) if side_n else 0.0,
                    }
                    for champion, count in counts[side][phase].items()
                ]
                rows.sort(key=lambda row: (-row["count"], first_seq[side][phase][row["champion_id"]]))
                phase_rows[phase] = rows
            priorities[side] = {"games": side_n, **phase_rows}
        return priorities

    def team_profile(
        self, team_id: str, as_of: datetime | None = None, half_life: float = DEFAULT_HALF_LIFE_DAYS
    ) -> dict:
        m = self.model
        as_of = as_of or datetime.now(timezone.utc)
        games = [g for g in m.team_games(team_id) if g.started_at < as_of]
        n = len(games)
        bans, first_bans, banned_against, picks, pick_wins = (Counter() for _ in range(5))
        blue = wins = 0
        by_game_number: dict[int, list[bool]] = defaultdict(list)
        for g in games:
            side = g.sides[team_id]
            opp = g.opponent(team_id)
            blue += side.side == "blue"
            wins += side.won
            by_game_number[g.game_number].append(side.won)
            for a in side.bans:
                bans[a.champion_id] += 1
                if a.seq <= FIRST_BAN_PHASE:
                    first_bans[a.champion_id] += 1
            for a in opp.bans:
                banned_against[a.champion_id] += 1
            for a in side.picks:
                picks[a.champion_id] += 1
                pick_wins[a.champion_id] += side.won

        def top(counter: Counter, k: int = 10, wins_c: Counter | None = None) -> list[dict]:
            rows = []
            for champ, c in counter.most_common(k):
                row = {"champion_id": champ, "champion": m.champions.get(champ, champ), "count": c, "games": n}
                if wins_c is not None:
                    row["wins"] = wins_c[champ]
                rows.append(row)
            return rows

        first_phase_priorities = self._first_phase_priorities(team_id, games)
        for side_priorities in first_phase_priorities.values():
            side_priorities["bans"] = side_priorities["bans"][:10]
            side_priorities["picks"] = side_priorities["picks"][:10]

        players = []
        for p in self.roster(team_id, as_of):
            pool = self.player_pool(p, as_of, half_life)
            players.append(
                {
                    "player_id": p,
                    "player": m.players.get(p, p),
                    "role": m.player_roles.get(p, ""),
                    "distinct_champions": len(pool),
                    "pool": [e.as_dict(m) for e in pool[:8]],
                }
            )

        return {
            "team_id": team_id,
            "team": m.teams.get(team_id, team_id),
            "games": n,
            "wins": wins,
            "blue_games": blue,
            "first_seen": games[0].started_at.date().isoformat() if games else None,
            "last_seen": games[-1].started_at.date().isoformat() if games else None,
            "bans": top(bans),
            "first_phase_bans": top(first_bans),
            "first_phase_priorities": first_phase_priorities,
            "banned_against": top(banned_against),
            "picks": top(picks, wins_c=pick_wins),
            "win_rate_by_game_number": {
                str(k): {"games": len(v), "wins": sum(v)} for k, v in sorted(by_game_number.items())
            },
            "fearless_depth": self.fearless_depth(team_id, games, half_life),
            "players": players,
        }

    def prep_sheet(
        self,
        us: str,
        opp: str,
        as_of: datetime | None = None,
        opp_side: str | None = None,
        *,
        locked: set[str] | None = None,
        taken: set[str] | None = None,
        half_life: float = DEFAULT_HALF_LIFE_DAYS,
        opp_filled_roles: set[str] | None = None,
    ) -> str:
        """Format the existing board and team profile as a shareable Markdown report."""
        as_of = as_of or datetime.now(timezone.utc)
        board = self.draft_board(
            us,
            opp,
            locked=set(locked or ()),
            taken=taken,
            as_of=as_of,
            half_life=half_life,
            k=8,
            opp_side=opp_side,
            opp_filled_roles=opp_filled_roles,
        )
        profile = self.team_profile(opp, as_of, half_life)
        losses = profile["games"] - profile["wins"]
        blue_share = round(100 * profile["blue_games"] / profile["games"]) if profile["games"] else 0
        lines = [
            f"# Prep sheet: {board['us']['team']} vs {board['opp']['team']} — {as_of.date().isoformat()}",
            "",
            "## Opponent snapshot",
            f"- Record: {profile['wins']}–{losses} ({profile['games']} games)",
            f"- Blue-side share: {profile['blue_games']}/{profile['games']} games ({blue_share}%)",
            "",
            "## First-phase priorities",
        ]

        sides = (opp_side,) if opp_side else ("blue", "red")
        priorities = profile["first_phase_priorities"]
        for side in sides:
            data = priorities[side]
            game_label = "game" if data["games"] == 1 else "games"
            lines.extend(("", f"### {side.title()} side ({data['games']} {game_label})"))
            for phase, label, actions in (("bans", "Bans", "1–6"), ("picks", "Picks", "7–12")):
                lines.extend(("", f"**{label} (actions {actions})**"))
                rows = data[phase][:5]
                if rows:
                    lines.extend(
                        f"- {row['champion']} — {row['count']}/{row['games']} games ({round(100 * row['share'])}%)"
                        for row in rows
                    )
                else:
                    lines.append("- No first-phase data.")

        lines.extend(("", "## Top 8 ban suggestions"))
        for index, threat in enumerate(board["ban_suggestions"], start=1):
            if threat["evidence"] == "personal":
                win_label = "win" if threat["wins"] == 1 else "wins"
                game_label = "game" if threat["games"] == 1 else "games"
                evidence = (
                    f"{threat['wins']} {win_label} in {threat['games']} {game_label}; "
                    f"last played {threat['last_played']}"
                )
            else:
                evidence = f"role meta; {threat['games']} personal games"
            lines.append(
                f"{index}. **{threat['champion']}** — {threat['player']} ({threat['role']}); "
                f"evidence: {evidence}."
            )
        if not board["ban_suggestions"]:
            lines.append("- No ban suggestions available.")

        lines.extend(("", "## Opponent players: top available champions"))
        for player in board["opp"]["players"]:
            lines.extend(("", f"### {player['player']} ({player['role']})"))
            entries = player["available"][:3]
            if entries:
                for entry in entries:
                    game_label = "game" if entry["games"] == 1 else "games"
                    win_label = "win" if entry["wins"] == 1 else "wins"
                    lines.append(
                        f"- {entry['champion']} — {entry['wins']} {win_label} in "
                        f"{entry['games']} {game_label}; last played {entry['last_played']}"
                    )
            else:
                lines.append("- No available champion history.")
        return "\n".join(lines)

    def fearless_depth(
        self, team_id: str, games: list[Game], half_life: float = DEFAULT_HALF_LIFE_DAYS
    ) -> dict:
        """How deep the team's pools go once Fearless locks start to bite."""
        per_series: dict[str, list[Game]] = defaultdict(list)
        for g in games:
            per_series[g.series_id].append(g)
        comfort_by_game: dict[int, list[float]] = defaultdict(list)
        long_series = 0
        for series_games in per_series.values():
            series_games.sort(key=lambda g: g.game_number)
            if len(series_games) >= 3:
                long_series += 1
            for g in series_games:
                side = g.sides[team_id]
                hits = 0
                for player, champ in side.players.items():
                    top5 = {e.champion_id for e in self.player_pool(player, g.started_at, half_life)[:5]}
                    hits += champ in top5
                if side.players:
                    comfort_by_game[g.game_number].append(hits / len(side.players))
        return {
            "series_with_3_plus_games": long_series,
            "comfort_pick_rate_by_game_number": {
                str(k): {"games": len(v), "rate": round(sum(v) / len(v), 3)}
                for k, v in sorted(comfort_by_game.items())
            },
        }

    # ---- the board ---------------------------------------------------------

    def draft_board(
        self,
        us: str,
        opp: str,
        locked: set[str],
        taken: set[str] | None = None,
        as_of: datetime | None = None,
        half_life: float = DEFAULT_HALF_LIFE_DAYS,
        k: int = 8,
        opp_side: str | None = None,
        opp_filled_roles: set[str] | None = None,
    ) -> dict:
        m = self.model
        as_of = as_of or datetime.now(timezone.utc)
        if opp_side not in (None, "blue", "red"):
            raise ValueError("opp_side must be 'blue' or 'red'")
        unavailable = set(locked) | set(taken or ())
        opp_players = self.roster(opp, as_of)
        our_players = self.roster(us, as_of)
        filled_roles = set(opp_filled_roles or ())
        remaining_opp_players = [
            player for player in opp_players if m.player_roles.get(player) not in filled_roles
        ]

        threats = self.pick_threats(remaining_opp_players, as_of, unavailable, half_life)
        first_phase_targets = []
        if opp_side:
            opp_games = [g for g in m.team_games(opp) if g.started_at < as_of]
            priorities = self._first_phase_priorities(opp, opp_games)[opp_side]["picks"]
            pick_shares = {row["champion_id"]: row["share"] for row in priorities}
            threats = [
                {**threat, "first_phase_pick_share": pick_shares.get(threat["champion_id"], 0.0)}
                for threat in threats
            ]
            first_phase_targets = sorted(
                threats,
                key=lambda threat: -(threat["score"] * (1 + threat["first_phase_pick_share"])),
            )[:k]
        ban_suggestions = threats[:k]

        def players_view(players: list[str]) -> list[dict]:
            rows = []
            for p in players:
                pool = self.player_pool(p, as_of, half_life)
                total = sum(e.weight for e in pool) or 1.0
                lost = sum(e.weight for e in pool if e.champion_id in locked)
                rows.append(
                    {
                        "player_id": p,
                        "player": m.players.get(p, p),
                        "role": m.player_roles.get(p, ""),
                        "pool_locked_share": round(lost / total, 3),
                        "locked_comfort": [e.as_dict(m) for e in pool[:5] if e.champion_id in locked],
                        "available": [e.as_dict(m) for e in pool if e.champion_id not in unavailable][:5],
                    }
                )
            return rows

        return {
            "as_of": as_of.isoformat(),
            "us": {"team_id": us, "team": m.teams.get(us, us), "players": players_view(our_players)},
            "opp": {"team_id": opp, "team": m.teams.get(opp, opp), "players": players_view(opp_players)},
            "locked": sorted(m.champions.get(c, c) for c in locked),
            "opp_side": opp_side,
            "opp_filled_roles": sorted(filled_roles),
            "ban_suggestions": ban_suggestions,
            "first_phase_targets": first_phase_targets,
        }
