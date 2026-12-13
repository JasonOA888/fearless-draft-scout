"""In-memory model of every valid LoL game: drafts, rosters, series order."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .data import read_csv
from .extract import DraftAction, load_draft_cache
from .roles import ROLES, infer_roles


@dataclass
class Side:
    team_id: str
    team_name: str
    side: str
    won: bool
    bans: list[DraftAction] = field(default_factory=list)
    picks: list[DraftAction] = field(default_factory=list)
    players: dict[str, str] = field(default_factory=dict)  # player_id -> champion_id


@dataclass
class Game:
    series_id: str
    game_id: str
    game_number: int
    patch: str
    started_at: datetime
    event: str
    sides: dict[str, Side]  # team_id -> Side
    draft: list[DraftAction]

    def opponent(self, team_id: str) -> Side:
        return next(s for t, s in self.sides.items() if t != team_id)


@dataclass
class Series:
    series_id: str
    event: str
    scheduled_start: str
    games: list[Game]

    @property
    def team_ids(self) -> list[str]:
        return list(self.games[0].sides) if self.games else []


@dataclass
class Model:
    games: dict[str, Game]
    series: dict[str, Series]
    teams: dict[str, str]
    players: dict[str, str]
    champions: dict[str, str]
    player_roles: dict[str, str]
    player_team: dict[str, str]

    def team_games(self, team_id: str) -> list[Game]:
        return sorted(
            (g for g in self.games.values() if team_id in g.sides), key=lambda g: g.started_at
        )

    def current_roster(self, team_id: str) -> list[str]:
        """Players of the team's latest game, ordered top to support."""
        games = self.team_games(team_id)
        if not games:
            return []
        ids = list(games[-1].sides[team_id].players)
        order = {r: i for i, r in enumerate(ROLES)}
        return sorted(ids, key=lambda p: order.get(self.player_roles.get(p, ""), 9))


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def build_model(data_dir: Path, drafts_csv: Path) -> Model:
    meta = data_dir / "meta"
    series_rows = {r["series_id"]: r for r in read_csv(data_dir / "lol" / "series.csv", title=None)}
    champions = {r["character_id"]: r["name"] for r in read_csv(meta / "characters.csv")}
    teams = {r["team_id"]: r["name"] for r in read_csv(meta / "teams.csv")}
    players = {r["player_id"]: r["name"] for r in read_csv(meta / "players.csv")}

    drafts: dict[tuple[str, int, str], list[DraftAction]] = defaultdict(list)
    for a in load_draft_cache(drafts_csv):
        drafts[(a.series_id, a.session, a.game_id)].append(a)

    games: dict[str, Game] = {}
    for r in read_csv(meta / "games.csv"):
        if r["session_valid"] != "True" or r["finished"] != "True" or not r["winner_team_id"]:
            continue
        draft = sorted(drafts.get((r["series_id"], int(r["session"]), r["game_id"]), []), key=lambda a: a.seq)
        sides = {}
        for n in ("1", "2"):
            tid = r[f"team{n}_id"]
            sides[tid] = Side(tid, r[f"team{n}_name"], r[f"team{n}_side"], r["winner_team_id"] == tid)
        for a in draft:
            if a.team_id in sides:
                (sides[a.team_id].bans if a.action == "ban" else sides[a.team_id].picks).append(a)
        s = series_rows.get(r["series_id"], {})
        games[r["game_id"]] = Game(
            series_id=r["series_id"],
            game_id=r["game_id"],
            game_number=int(r["game_number"]),
            patch=r["patch"],
            started_at=_ts(r["started_at"]),
            event=s.get("event", ""),
            sides=sides,
            draft=draft,
        )

    lineups: list[list[tuple[str, str]]] = []
    player_team: dict[str, tuple[datetime, str]] = {}
    for r in read_csv(meta / "rosters.csv"):
        g = games.get(r["game_id"])
        if g is None or r["team_id"] not in g.sides or r["participation_status"] != "active":
            continue
        g.sides[r["team_id"]].players[r["player_id"]] = r["character_id"]
        if r["player_id"] not in player_team or player_team[r["player_id"]][0] < g.started_at:
            player_team[r["player_id"]] = (g.started_at, r["team_id"])
    for g in games.values():
        for side in g.sides.values():
            if len(side.players) == 5:
                lineups.append(list(side.players.items()))

    series: dict[str, Series] = {}
    for g in games.values():
        s = series.setdefault(
            g.series_id,
            Series(g.series_id, g.event, series_rows.get(g.series_id, {}).get("scheduled_start", ""), []),
        )
        s.games.append(g)
    for s in series.values():
        s.games.sort(key=lambda g: g.game_number)

    return Model(
        games=games,
        series=series,
        teams=teams,
        players=players,
        champions=champions,
        player_roles=infer_roles(lineups),
        player_team={p: t for p, (_, t) in player_team.items()},
    )
