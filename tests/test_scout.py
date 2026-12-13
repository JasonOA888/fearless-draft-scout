from datetime import datetime, timezone

from conftest import ACTIONS, G1
from fearless_scout.scout import locked_champions

G1_PICKS = {G1[i] for i in range(20) if ACTIONS[i] == "pick"}


def test_model_loads_games_and_rosters(scout):
    m = scout.model
    assert set(m.games) == {"g1", "g2", "g3"}
    assert [g.game_number for g in m.series["100"].games] == [1, 2]
    g1 = m.games["g1"]
    assert len(g1.sides["1"].bans) == 5 and len(g1.sides["1"].picks) == 5
    assert len(g1.sides["2"].players) == 5


def test_hard_fearless_locks_previous_picks_for_both_teams(scout):
    assert locked_champions(scout.model, "100", 1) == set()
    assert locked_champions(scout.model, "100", 2) == G1_PICKS


def test_board_never_suggests_a_locked_champion(scout):
    as_of = datetime(2025, 3, 9, tzinfo=timezone.utc)
    board = scout.draft_board("1", "2", locked=G1_PICKS, as_of=as_of)
    assert board["ban_suggestions"]
    assert not {t["champion_id"] for t in board["ban_suggestions"]} & G1_PICKS
    for p in board["opp"]["players"]:
        assert not {e["champion_id"] for e in p["available"]} & G1_PICKS
        assert 0.0 < p["pool_locked_share"] < 1.0


def test_as_of_hides_future_games(scout):
    before = datetime(2025, 3, 1, 10, 0, tzinfo=timezone.utc)
    assert scout.player_pool("1", before) == []
    after = datetime(2025, 3, 2, tzinfo=timezone.utc)
    assert sum(e.games for e in scout.player_pool("1", after)) == 2


def test_team_profile_counts(scout):
    p = scout.team_profile("1", as_of=datetime(2025, 4, 1, tzinfo=timezone.utc))
    assert p["games"] == 3 and p["wins"] == 2 and p["blue_games"] == 1
    assert sum(r["count"] for r in p["picks"]) <= 15
    assert p["win_rate_by_game_number"] == {"1": {"games": 2, "wins": 1}, "2": {"games": 1, "wins": 1}}
