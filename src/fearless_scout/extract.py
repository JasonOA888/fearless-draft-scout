"""Stream GRID feeds and keep only the draft: one row per ban or pick.

Feeds are 50-150x larger once decompressed, so lines are filtered by substring
before JSON parsing, and only draft and game-rollback events are decoded.
"""

from __future__ import annotations

import csv
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import astuple, dataclass, fields
from pathlib import Path

from .data import open_text, read_csv

DRAFT_TYPES = {"team-banned-character": "ban", "team-picked-character": "pick"}
UNDO_TYPES = {"team-!banned-character", "team-!picked-character"}
ROLLBACK_GAME = "series-!started-game"
_NEEDLES = ("-character", ROLLBACK_GAME)


@dataclass(frozen=True)
class DraftAction:
    series_id: str
    session: int
    game_id: str
    seq: int
    action: str
    team_id: str
    champion_id: str
    champion: str


COLUMNS = [f.name for f in fields(DraftAction)]


def extract_feed(path: Path) -> list[DraftAction]:
    """Return the final draft of every game in one feed file, rollbacks applied."""
    actions: dict[tuple[int, str, int], DraftAction] = {}
    rolled_back: set[tuple[int, str]] = set()
    session = 0
    with open_text(path) as f:
        for line in f:
            if "grid-started-feed" in line:
                session += 1
            if not any(n in line for n in _NEEDLES):
                continue
            envelope = json.loads(line)
            series_id = str(envelope["seriesId"])
            for event in envelope["events"]:
                etype = event["type"]
                if etype == ROLLBACK_GAME:
                    rolled_back.add((max(session, 1), str(event["target"]["id"])))
                    continue
                if etype not in DRAFT_TYPES and etype not in UNDO_TYPES:
                    continue
                game = event["seriesStateDelta"]["games"][0]
                game_key = (max(session, 1), str(game["id"]))
                if etype in UNDO_TYPES:
                    _undo(actions, game_key, etype, str(event["actor"]["id"]), str(event["target"]["id"]))
                    continue
                draft = game["draftActions"][0]
                key = (*game_key, int(draft["sequenceNumber"]))
                actions[key] = DraftAction(
                    series_id=series_id,
                    session=key[0],
                    game_id=key[1],
                    seq=key[2],
                    action=DRAFT_TYPES[etype],
                    team_id=str(draft["drafter"]["id"]),
                    champion_id=str(draft["draftable"]["id"]),
                    champion=draft["draftable"].get("name") or event["target"]["state"].get("name", ""),
                )
    kept = [a for k, a in actions.items() if (k[0], k[1]) not in rolled_back]
    return sorted(kept, key=lambda a: (a.session, a.game_id, a.seq))


def _undo(actions: dict, game_key: tuple[int, str], etype: str, team_id: str, champion_id: str) -> None:
    """Remove the latest matching action: undo events carry no draft sequence number."""
    action = "ban" if "banned" in etype else "pick"
    for key in sorted((k for k in actions if k[:2] == game_key), reverse=True):
        a = actions[key]
        if a.action == action and a.team_id == team_id and a.champion_id == champion_id:
            del actions[key]
            return


def _extract_one(path: str) -> list[tuple]:
    return [astuple(a) for a in extract_feed(Path(path))]


def build_draft_cache(data_dir: Path, out: Path, workers: int | None = None) -> int:
    series = read_csv(data_dir / "lol" / "series.csv", title=None)
    paths = [str(data_dir / s["file"]) for s in series if (data_dir / s["file"]).is_file()]
    rows: list[tuple] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for chunk in pool.map(_extract_one, paths, chunksize=4):
            rows.extend(chunk)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows(rows)
    tmp.replace(out)
    return len(rows)


def load_draft_cache(path: Path) -> list[DraftAction]:
    with open(path, encoding="utf-8", newline="") as f:
        return [
            DraftAction(**{**r, "session": int(r["session"]), "seq": int(r["seq"])})
            for r in csv.DictReader(f)
        ]
