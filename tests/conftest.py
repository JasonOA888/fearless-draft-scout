"""Builds a tiny synthetic GRID-shaped data directory. No real match data is used."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
import zstandard

CHAMPS = {f"c{i:02d}": f"Champ{i:02d}" for i in range(1, 41)}
TEAMS = {"1": "Alpha Esports", "2": "Beta Gaming"}
PLAYERS = {str(i): f"Player{i}" for i in range(1, 11)}
ROSTER = {"1": ["1", "2", "3", "4", "5"], "2": ["6", "7", "8", "9", "10"]}

# Standard draft order: ban phase 1, pick phase 1, ban phase 2, pick phase 2.
ORDER = ["B", "R", "B", "R", "B", "R", "B", "R", "R", "B", "B", "R", "R", "B", "R", "B", "R", "B", "B", "R"]
ACTIONS = ["ban"] * 6 + ["pick"] * 6 + ["ban"] * 4 + ["pick"] * 4


def draft_event(series_id, game_id, seq, action, team_id, champ):
    return {
        "id": f"e-{game_id}-{seq}",
        "type": f"team-{'banned' if action == 'ban' else 'picked'}-character",
        "actor": {"type": "team", "id": team_id, "state": {"id": team_id}},
        "action": "banned" if action == "ban" else "picked",
        "target": {"type": "character", "id": champ, "state": {"id": champ, "name": CHAMPS[champ]}},
        "seriesStateDelta": {
            "id": series_id,
            "games": [{"id": game_id, "draftActions": [{
                "id": f"draft-action-{seq}", "sequenceNumber": seq, "type": action,
                "drafter": {"id": team_id, "type": "team"},
                "draftable": {"id": champ, "type": "character", "name": CHAMPS[champ]},
            }]}],
        },
        "seriesState": {"id": series_id},
        "includesFullState": False,
    }


def envelope(series_id, n, events):
    return {"id": f"env-{n}", "correlationId": "x", "occurredAt": "2025-01-01T00:00:00Z",
            "seriesId": series_id, "sequenceNumber": n, "events": events}


def simple(series_id, etype, target_id="", target_type="feed"):
    actor, action, ttype = etype.split("-")
    return {"id": f"{etype}-{target_id}", "type": etype, "actor": {"type": actor, "id": series_id},
            "action": action, "target": {"type": ttype, "id": target_id},
            "seriesStateDelta": {"id": series_id}, "seriesState": {"id": series_id}, "includesFullState": False}


def game_draft(series_id, game_id, blue, red, champs):
    team = {"B": blue, "R": red}
    return [draft_event(series_id, game_id, i + 1, ACTIONS[i], team[ORDER[i]], champs[i]) for i in range(20)]


def picks_by_team(blue, red, champs):
    out = {blue: [], red: []}
    team = {"B": blue, "R": red}
    for i, c in enumerate(champs):
        if ACTIONS[i] == "pick":
            out[team[ORDER[i]]].append(c)
    return out


def write_zst(path: Path, envelopes):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = "".join(json.dumps(e) + "\n" for e in envelopes).encode()
    path.write_bytes(zstandard.ZstdCompressor().compress(data))


def write_csv(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def champ_list(start):
    keys = list(CHAMPS)
    return [keys[(start + i) % len(keys)] for i in range(20)]


# Series S1 (two games). Game 1 picks are locked for game 2 under Fearless.
G1 = champ_list(0)
G2 = [c for c in CHAMPS if c not in {G1[i] for i in range(20) if ACTIONS[i] == "pick"}][:20]
# Series S2, a week later, Beta on blue.
G3 = champ_list(5)


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("grid")
    s1 = [
        envelope("100", 1, [simple("100", "grid-started-feed")]),
        envelope("100", 2, game_draft("100", "g1", "1", "2", G1)),
        # A ban that the feed later reverses.
        envelope("100", 3, [draft_event("100", "gx", 1, "ban", "1", "c40")]),
        envelope("100", 4, [simple("100", "series-!started-game", "gx", "game")]),
        envelope("100", 5, game_draft("100", "g2", "2", "1", G2[:19] + ["c39"])),
        envelope("100", 6, [{**simple("100", "team-!picked-character", "c39", "character"),
                             "actor": {"type": "team", "id": "1"},
                             "seriesStateDelta": {"id": "100", "games": [{"id": "g2", "statePath": []}]}}]),
        envelope("100", 7, [draft_event("100", "g2", 20, "pick", "1", G2[19])]),
    ]
    write_zst(root / "lol" / "events_100_grid.jsonl.zst", s1)
    write_zst(root / "lol" / "events_200_grid.jsonl.zst", [
        envelope("200", 1, [simple("200", "grid-started-feed")]),
        envelope("200", 2, game_draft("200", "g3", "2", "1", G3)),
    ])
    write_csv(root / "lol" / "series.csv", [
        {"series_id": "100", "event": "Test League 2025", "stage": "Groups", "scheduled_start": "2025-03-01T10:00:00Z",
         "teams": "Alpha Esports vs Beta Gaming", "file": "lol/events_100_grid.jsonl.zst"},
        {"series_id": "200", "event": "Test League 2025", "stage": "Groups", "scheduled_start": "2025-03-08T10:00:00Z",
         "teams": "Beta Gaming vs Alpha Esports", "file": "lol/events_200_grid.jsonl.zst"},
    ])
    meta = root / "meta"
    write_csv(meta / "characters.csv", [{"title": "lol", "character_id": k, "name": v, "games_played": 1} for k, v in CHAMPS.items()])
    write_csv(meta / "teams.csv", [{"title": "lol", "team_id": k, "name": v} for k, v in TEAMS.items()])
    write_csv(meta / "players.csv", [{"title": "lol", "player_id": k, "name": v} for k, v in PLAYERS.items()])
    games = [("100", "g1", 1, "1", "2", "2025-03-01T10:10:00Z", "1", G1),
             ("100", "g2", 2, "2", "1", "2025-03-01T11:10:00Z", "1", G2),
             ("200", "g3", 1, "2", "1", "2025-03-08T10:10:00Z", "2", G3)]
    game_rows, roster_rows = [], []
    for sid, gid, num, blue, red, start, winner, champs in games:
        game_rows.append({"title": "lol", "series_id": sid, "game_id": gid, "game_number": num, "map": "Rift", "patch": "15.1",
                          "started_at": start, "finished": "True", "winner_team_id": winner,
                          "team1_id": blue, "team1_name": TEAMS[blue], "team1_side": "blue", "team1_score": 10,
                          "team2_id": red, "team2_name": TEAMS[red], "team2_side": "red", "team2_score": 5,
                          "session": 1, "session_valid": "True"})
        for team, picked in picks_by_team(blue, red, champs).items():
            for player, champ in zip(ROSTER[team], picked):
                roster_rows.append({"title": "lol", "series_id": sid, "game_id": gid, "game_number": num, "team_id": team,
                                    "team_name": TEAMS[team], "side": "blue" if team == blue else "red",
                                    "player_id": player, "player_name": PLAYERS[player], "character_id": champ,
                                    "character_name": CHAMPS[champ], "participation_status": "active", "session": 1})
    write_csv(meta / "games.csv", game_rows)
    write_csv(meta / "rosters.csv", roster_rows)
    return root


@pytest.fixture(scope="session")
def scout(data_dir, tmp_path_factory):
    from fearless_scout.extract import build_draft_cache
    from fearless_scout.model import build_model
    from fearless_scout.scout import Scout

    drafts = tmp_path_factory.mktemp("cache") / "drafts.csv"
    build_draft_cache(data_dir, drafts, workers=1)
    return Scout(build_model(data_dir, drafts))
