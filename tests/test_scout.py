from collections import Counter
from datetime import datetime, timezone

from conftest import ACTIONS, G1, G2, G3
from fearless_scout.scout import DEFAULT_HALF_LIFE_DAYS, locked_champions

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


def test_board_side_first_phase_targets_and_shares(scout):
    as_of = datetime(2025, 3, 9, tzinfo=timezone.utc)
    unavailable = set()
    board = scout.draft_board("1", "2", locked=unavailable, as_of=as_of, opp_side="blue", k=100)
    threats = scout.pick_threats(
        scout.roster("2", as_of), as_of, unavailable, DEFAULT_HALF_LIFE_DAYS
    )
    blue_first_picks = [G2[i] for i in (6, 9, 10)] + [G3[i] for i in (6, 9, 10)]
    expected_shares = {champ: count / 2 for champ, count in Counter(blue_first_picks).items()}
    expected_bans = threats[:100]
    expected_targets = sorted(
        threats,
        key=lambda row: -(row["score"] * (1 + expected_shares.get(row["champion_id"], 0.0))),
    )[:100]

    assert [row["champion_id"] for row in board["ban_suggestions"]] == [
        row["champion_id"] for row in expected_bans
    ]
    assert all(
        row["first_phase_pick_share"] == expected_shares.get(row["champion_id"], 0.0)
        for row in board["ban_suggestions"]
    )
    assert [row["champion_id"] for row in board["first_phase_targets"]] == [
        row["champion_id"] for row in expected_targets
    ]


def test_board_side_first_phase_shares_respect_as_of_and_unavailable(scout):
    as_of = datetime(2025, 3, 5, tzinfo=timezone.utc)
    unavailable = {G2[6]}
    board = scout.draft_board("1", "2", locked=unavailable, as_of=as_of, opp_side="blue", k=100)

    assert all(row["champion_id"] not in unavailable for row in board["first_phase_targets"])
    assert all("first_phase_pick_share" in row for row in board["ban_suggestions"])
    assert all("first_phase_pick_share" in row for row in board["first_phase_targets"])
    assert next(row for row in board["ban_suggestions"] if row["champion_id"] == G2[9])["first_phase_pick_share"] == 1.0
    assert next(row for row in board["ban_suggestions"] if row["champion_id"] == G3[6])["first_phase_pick_share"] == 0.0


def test_board_filled_roles_filter_suggestions_and_targets(scout):
    as_of = datetime(2025, 3, 9, tzinfo=timezone.utc)
    filled_roles = {scout.model.player_roles["6"]}
    baseline = scout.draft_board("1", "2", locked=set(), as_of=as_of, opp_side="blue", k=100)
    board = scout.draft_board(
        "1", "2", locked=set(), as_of=as_of, opp_side="blue", k=100,
        opp_filled_roles=filled_roles,
    )
    remaining_players = [
        player for player in scout.roster("2", as_of)
        if scout.model.player_roles.get(player) not in filled_roles
    ]
    expected_threats = scout.pick_threats(
        remaining_players, as_of, set(), DEFAULT_HALF_LIFE_DAYS
    )
    pick_shares = {
        row["champion_id"]: row["first_phase_pick_share"]
        for row in baseline["ban_suggestions"]
    }
    expected_targets = sorted(
        expected_threats,
        key=lambda row: -(row["score"] * (1 + pick_shares.get(row["champion_id"], 0.0))),
    )[:100]

    assert board["opp_filled_roles"] == sorted(filled_roles)
    assert [row["champion_id"] for row in board["ban_suggestions"]] == [
        row["champion_id"] for row in expected_threats
    ]
    assert [row["champion_id"] for row in board["first_phase_targets"]] == [
        row["champion_id"] for row in expected_targets
    ]
    assert all(row["role"] not in filled_roles for row in board["ban_suggestions"])
    assert all(row["role"] not in filled_roles for row in board["first_phase_targets"])
    empty_roles = scout.draft_board(
        "1", "2", locked=set(), as_of=as_of, opp_side="blue", k=100,
        opp_filled_roles=set(),
    )
    assert empty_roles["ban_suggestions"] == baseline["ban_suggestions"]
    assert empty_roles["first_phase_targets"] == baseline["first_phase_targets"]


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


def test_team_profile_first_phase_priorities_by_side(scout):
    p = scout.team_profile("1", as_of=datetime(2025, 4, 1, tzinfo=timezone.utc))
    priorities = p["first_phase_priorities"]

    blue = priorities["blue"]
    assert blue["games"] == 1
    assert [(r["champion_id"], r["count"], r["games"], r["share"]) for r in blue["bans"]] == [
        (G1[i], 1, 1, 1.0) for i in (0, 2, 4)
    ]
    assert [(r["champion_id"], r["count"], r["share"]) for r in blue["picks"]] == [
        (G1[i], 1, 1.0) for i in (6, 9, 10)
    ]

    red = priorities["red"]
    assert red["games"] == 2
    assert [(r["champion_id"], r["count"], r["games"], r["share"]) for r in red["bans"]] == [
        (champ, 1, 2, 0.5)
        for i in (1, 3, 5)
        for champ in (G2[i], G3[i])
    ]
    assert [(r["champion_id"], r["count"], r["games"], r["share"]) for r in red["picks"]] == [
        (G2[7], 2, 2, 1.0),
        (G3[7], 1, 2, 0.5),
        (G2[8], 1, 2, 0.5),
        (G2[11], 1, 2, 0.5),
        (G3[11], 1, 2, 0.5),
    ]


def test_team_profile_first_phase_priorities_respect_as_of(scout):
    p = scout.team_profile("1", as_of=datetime(2025, 3, 5, tzinfo=timezone.utc))
    red = p["first_phase_priorities"]["red"]
    assert red["games"] == 1
    assert [(r["champion_id"], r["count"], r["share"]) for r in red["bans"]] == [
        (G2[i], 1, 1.0) for i in (1, 3, 5)
    ]


def test_prep_sheet_contains_date_filtered_profile_and_board(scout):
    as_of = datetime(2025, 3, 5, tzinfo=timezone.utc)
    prep = scout.prep_sheet("1", "2", as_of=as_of, opp_side="blue")
    board = scout.draft_board("1", "2", locked=set(), as_of=as_of, opp_side="blue")

    assert prep.startswith("# Prep sheet: Alpha Esports vs Beta Gaming — 2025-03-05")
    assert "- Record: 0–2 (2 games)" in prep
    assert "- Blue-side share: 1/2 games (50%)" in prep
    assert "### Blue side (1 game)" in prep
    assert "### Red side" not in prep
    assert "Champ01 — 1/1 games (100%)" in prep
    assert "## Top 8 ban suggestions" in prep
    for threat in board["ban_suggestions"]:
        assert f"**{threat['champion']}** — {threat['player']} ({threat['role']}); evidence:" in prep
    for player in board["opp"]["players"]:
        assert f"### {player['player']} ({player['role']})" in prep
        for entry in player["available"][:3]:
            game_label = "game" if entry["games"] == 1 else "games"
            win_label = "win" if entry["wins"] == 1 else "wins"
            assert (
                f"{entry['champion']} — {entry['wins']} {win_label} in "
                f"{entry['games']} {game_label}"
            ) in prep


def test_prep_sheet_includes_both_sides_without_side_selection(scout):
    prep = scout.prep_sheet(
        "1", "2", as_of=datetime(2025, 3, 9, tzinfo=timezone.utc)
    )

    assert "### Blue side (2 games)" in prep
    assert "### Red side (1 game)" in prep
