import random

from fearless_scout.roles import ROLES, infer_roles


def test_recovers_roles_from_shuffled_rosters():
    rng = random.Random(7)
    players = {role: [f"{role}-{i}" for i in range(6)] for role in ROLES}
    champs = {role: [f"{role}-champ-{i}" for i in range(8)] for role in ROLES}
    lineups = []
    for _ in range(300):
        lineup = [(rng.choice(players[r]), rng.choice(champs[r])) for r in ROLES]
        if rng.random() < 0.25:
            rng.shuffle(lineup)
        lineups.append(lineup)
    roles = infer_roles(lineups)
    assert all(roles[p] == r for r in ROLES for p in players[r])
