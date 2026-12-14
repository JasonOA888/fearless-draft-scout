"""Local web app: a stdlib HTTP server with a JSON API and a static front end.

It binds to 127.0.0.1 by default; derived data never leaves the machine.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlparse

from .evaluate import fearless_audit
from .scout import DEFAULT_HALF_LIFE_DAYS, Scout, locked_champions

STATIC_TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}


def _as_of(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _ids(value: str | None) -> set[str]:
    return {v for v in (value or "").split(",") if v}


class Api:
    def __init__(self, scout: Scout):
        self.scout = scout
        self.model = scout.model

    def meta(self, q: dict) -> dict:
        m = self.model
        teams = []
        for tid, name in m.teams.items():
            games = m.team_games(tid)
            if games:
                teams.append(
                    {"team_id": tid, "team": name, "games": len(games), "last_event": games[-1].event,
                     "last_seen": games[-1].started_at.date().isoformat()}
                )
        teams.sort(key=lambda t: t["team"].lower())
        champs = sorted(({"champion_id": c, "champion": n} for c, n in m.champions.items()), key=lambda c: c["champion"])
        return {"teams": teams, "champions": champs, "games": len(m.games), "series": len(m.series)}

    def team(self, q: dict) -> dict:
        tid = q["id"]
        return self.scout.team_profile(tid, _as_of(q.get("as_of")), float(q.get("half_life", DEFAULT_HALF_LIFE_DAYS)))

    def board(self, q: dict) -> dict:
        return self.scout.draft_board(
            us=q["us"], opp=q["opp"], locked=_ids(q.get("locked")), taken=_ids(q.get("taken")),
            as_of=_as_of(q.get("as_of")), half_life=float(q.get("half_life", DEFAULT_HALF_LIFE_DAYS)),
            opp_side=q.get("opp_side") or None,
            opp_filled_roles=_ids(q.get("opp_filled_roles")),
        )

    def prep(self, q: dict) -> dict:
        return {
            "markdown": self.scout.prep_sheet(
                us=q["us"],
                opp=q["opp"],
                as_of=_as_of(q.get("as_of")),
                opp_side=q.get("opp_side") or None,
                locked=_ids(q.get("locked")),
                taken=_ids(q.get("taken")),
                half_life=float(q.get("half_life", DEFAULT_HALF_LIFE_DAYS)),
                opp_filled_roles=_ids(q.get("opp_filled_roles")),
            )
        }

    def series_list(self, q: dict) -> dict:
        tid = q["team"]
        rows = []
        for s in self.model.series.values():
            if s.games and tid in s.games[0].sides:
                rows.append(self._series_summary(s))
        rows.sort(key=lambda r: r["start"], reverse=True)
        return {"series": rows}

    def series(self, q: dict) -> dict:
        s = self.model.series[q["id"]]
        out = self._series_summary(s)
        out["games"] = []
        for g in s.games:
            out["games"].append(
                {
                    "game_number": g.game_number,
                    "started_at": g.started_at.isoformat(),
                    "patch": g.patch,
                    "locked_before": sorted(locked_champions(self.model, s.series_id, g.game_number)),
                    "sides": [
                        {"team_id": t, "team": sd.team_name, "side": sd.side, "won": sd.won,
                         "bans": [self.model.champions.get(a.champion_id, a.champion) for a in sd.bans],
                         "picks": [self.model.champions.get(a.champion_id, a.champion) for a in sd.picks]}
                        for t, sd in g.sides.items()
                    ],
                }
            )
        return out

    def _series_summary(self, s) -> dict:
        g0 = s.games[0]
        return {
            "series_id": s.series_id,
            "event": s.event,
            "start": g0.started_at.isoformat(),
            "teams": [{"team_id": t, "team": sd.team_name} for t, sd in g0.sides.items()],
            "score": {t: sum(g.sides[t].won for g in s.games) for t in g0.sides},
            "games": len(s.games),
        }

    def audit(self, q: dict) -> dict:
        return fearless_audit(self.scout)


def make_handler(api: Api):
    routes = {
        "/api/meta": api.meta,
        "/api/team": api.team,
        "/api/board": api.board,
        "/api/prep": api.prep,
        "/api/series-list": api.series_list,
        "/api/series": api.series,
        "/api/audit": api.audit,
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # quieter console
            pass

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            if url.path in routes:
                q = {k: v[-1] for k, v in parse_qs(url.query).items()}
                try:
                    payload, status = routes[url.path](q), HTTPStatus.OK
                except (KeyError, ValueError) as exc:
                    payload, status = {"error": f"bad request: {exc}"}, HTTPStatus.BAD_REQUEST
                self._send(status, json.dumps(payload).encode(), "application/json")
                return
            name = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
            suffix = "." + name.rsplit(".", 1)[-1] if "." in name else ""
            static = resources.files("fearless_scout") / "static"
            target = static / name
            if "/" in name or "\\" in name or ".." in name or suffix not in STATIC_TYPES or not target.is_file():
                self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
                return
            self._send(HTTPStatus.OK, target.read_bytes(), STATIC_TYPES[suffix])

    return Handler


def serve(scout: Scout, host: str = "127.0.0.1", port: int = 8090) -> None:
    server = ThreadingHTTPServer((host, port), make_handler(Api(scout)))
    print(f"Fearless Draft Scout running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
