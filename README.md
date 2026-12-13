# Fearless Draft Scout

A series-aware draft board for League of Legends **Fearless Draft**, built for Category 2 of the
Sky's The Limit 2026 Cloud9 x JetBrains Hackathon.

In Fearless Draft, every champion picked in a series is unavailable to both teams for the rest of
that series. By game 3 a player's comfort pool can be half gone, and last split's scouting report
stops being useful. Fearless Draft Scout answers the questions a coach asks between games:

- **What is still open to them?** Each opponent's recent champion pool, with locked champions
  struck through and the share of their recent games those locks cover.
- **What should we ban?** Champions ranked by how many picks the opponent's five players are
  expected to make on them, with the evidence behind each: the player, their games, wins and last
  date on it, or "role meta" when the threat comes from the wider meta rather than their history.
- **How do they draft?** First-phase bans, what opponents ban against them, most-picked
  champions, win rate by game number, and how far each game in a series strays from their comfort picks.
- **Replay any past series** game by game, with the board computed only from games played before
  that game, so you can check what it would have said at the time.

Everything runs locally. The app reads the GRID data from your own clone and never uploads it.

## Setup

Requires Python 3.11 or newer.

```bash
git clone https://github.com/cloud9esports/stl-hackathon-2026-grid-starter   # the data, kept outside this repo
git clone <this repo> fearless-scout
cd fearless-scout
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
```

The data directory defaults to `../stl-hackathon-2026-grid-starter`; set `STL_DATA_DIR` to use
another path.

## Usage

```bash
fearless-scout build            # extract every ban and pick into .cache/drafts.csv (about a minute)
fearless-scout serve            # open http://127.0.0.1:8090
fearless-scout scout "Cloud9 Kia"                 # a team's draft tendencies as JSON
fearless-scout evaluate --since 2026-01-01        # backtest the pick predictions
fearless-scout audit            # check that no champion repeats within a series
```

`.cache/` holds data derived from GRID and is git-ignored. Do not commit it.

## Coach prep sheet

Choose both teams and any opponent-side or draft controls, then click **Copy prep sheet** to copy
a Markdown scouting summary into team chat. It includes the opponent's record, first-phase priorities,
ban suggestions with evidence, and each player's top available champions, all filtered to the selected date.

## How it works

1. **Extract.** Streams each compressed League feed line by line, keeps only ban and pick events,
   applies undo events (`team-!picked-character`) and game rollbacks (`series-!started-game`), and
   separates feed sessions. Series are chosen from `lol/series.csv` and `meta/games.csv`; only games
   GRID marks valid and finished are used.
2. **Model.** Joins drafts with `meta/rosters.csv` by ID, and infers each player's role from the
   champions they play, because roster order is not reliable.
3. **Predict.** A player's chance of picking a champion is their recency-weighted history on it,
   smoothed toward the current pick rate of that champion in their role. Locked and already-drafted
   champions are removed and the rest renormalised. Ban targets are ranked by the sum over the five players.

See [METHODOLOGY.md](METHODOLOGY.md) for the details and backtest results, and
[TOOLING.md](TOOLING.md) for how the project was built.

## Tests

```bash
pytest
```

The tests use a small synthetic feed generated in `tests/conftest.py`; no GRID data is needed.

## Data license

The GRID data is licensed only for building, demonstrating and submitting hackathon projects during
the hackathon. This repository contains no GRID data, raw or derived. See the data repository's
`LICENSE.md`.

## License

MIT. See [LICENSE](LICENSE).
