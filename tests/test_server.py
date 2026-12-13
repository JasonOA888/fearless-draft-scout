import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from fearless_scout.server import Api, make_handler


@pytest.fixture()
def base_url(scout):
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Api(scout)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.status, r.read()


def test_meta_and_board(base_url):
    status, body = get(base_url + "/api/meta")
    meta = json.loads(body)
    assert status == 200 and meta["games"] == 3 and len(meta["teams"]) == 2
    status, body = get(base_url + "/api/board?us=1&opp=2&as_of=2025-03-01T11:00:00Z")
    assert status == 200 and json.loads(body)["opp"]["team"] == "Beta Gaming"


def test_board_api_accepts_opponent_side(base_url):
    status, body = get(
        base_url + "/api/board?us=1&opp=2&opp_side=blue&as_of=2025-03-05T00:00:00Z"
    )
    board = json.loads(body)
    assert status == 200
    assert board["opp_side"] == "blue"
    assert board["first_phase_targets"]
    assert all("first_phase_pick_share" in row for row in board["ban_suggestions"])


def test_board_api_filters_opponent_filled_roles(base_url):
    status, body = get(
        base_url + "/api/board?us=1&opp=2&opp_side=blue&opp_filled_roles=top,jungle&as_of=2025-03-09T00:00:00Z"
    )
    board = json.loads(body)
    assert status == 200
    assert board["opp_filled_roles"] == ["jungle", "top"]
    assert all(row["role"] not in board["opp_filled_roles"] for row in board["ban_suggestions"])
    assert all(row["role"] not in board["opp_filled_roles"] for row in board["first_phase_targets"])


def test_prep_api_returns_markdown_with_board_query_parameters(base_url):
    status, body = get(
        base_url + "/api/prep?us=1&opp=2&opp_side=blue&opp_filled_roles=top&locked=c01&taken=c02&half_life=21&as_of=2025-03-05T00:00:00Z"
    )
    payload = json.loads(body)
    assert status == 200
    assert set(payload) == {"markdown"}
    assert payload["markdown"].startswith(
        "# Prep sheet: Alpha Esports vs Beta Gaming — 2025-03-05"
    )
    assert "### Blue side (1 game)" in payload["markdown"]
    assert "### Red side" not in payload["markdown"]


def test_team_api_includes_side_specific_first_phase_priorities(base_url):
    status, body = get(base_url + "/api/team?id=1&as_of=2025-03-05T00:00:00Z")
    profile = json.loads(body)
    assert status == 200
    assert profile["first_phase_priorities"]["red"]["games"] == 1
    assert profile["first_phase_priorities"]["blue"]["games"] == 1


def test_series_replay(base_url):
    _, body = get(base_url + "/api/series?id=100")
    s = json.loads(body)
    assert [g["game_number"] for g in s["games"]] == [1, 2]
    assert len(s["games"][1]["locked_before"]) == 10


def test_static_and_errors(base_url):
    status, body = get(base_url + "/")
    assert status == 200 and b"Fearless Draft Scout" in body
    for path in ("/../pyproject.toml", "/nope.py", "/api/board"):
        with pytest.raises(urllib.error.HTTPError) as err:
            get(base_url + path)
        assert err.value.code in (400, 404)
