from collections import Counter

from conftest import G1, G2
from fearless_scout.extract import extract_feed


def test_extracts_every_ban_and_pick(data_dir):
    actions = extract_feed(data_dir / "lol" / "events_100_grid.jsonl.zst")
    per_game = Counter(a.game_id for a in actions)
    assert per_game == {"g1": 20, "g2": 20}
    g1 = [a.champion_id for a in actions if a.game_id == "g1"]
    assert g1 == G1


def test_rolled_back_game_is_dropped(data_dir):
    actions = extract_feed(data_dir / "lol" / "events_100_grid.jsonl.zst")
    assert not [a for a in actions if a.game_id == "gx"]


def test_undone_pick_is_replaced(data_dir):
    actions = extract_feed(data_dir / "lol" / "events_100_grid.jsonl.zst")
    last = [a for a in actions if a.game_id == "g2" and a.seq == 20]
    assert [a.champion_id for a in last] == [G2[19]]
    assert "c39" not in {a.champion_id for a in actions if a.game_id == "g2"}
