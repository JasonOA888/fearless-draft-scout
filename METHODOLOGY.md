# Methodology

## Question

Before each game of a Fearless series, which champions is the opponent most likely to pick, given
everything already locked earlier in the series? The answer drives ban suggestions and the
"remaining pool" view. Every number on screen has a sample size next to it, so a coach can tell a
signal from a single game.

## Data

The source is the GRID League of Legends event feeds and `meta/` tables from the official
hackathon repository (2025 and 2026 seasons: LCK, LEC, LTA, LCS and international events).

- Series and games come from `lol/series.csv` and `meta/games.csv`. Only finished games whose feed
  session GRID marks valid (`session_valid`) are used: 1,697 games in 728 series.
- Bans and picks come from `team-banned-character` / `team-picked-character` events, in draft order
  by `sequenceNumber`. The extractor applies undo events (`team-!picked-character`,
  `team-!banned-character`), drops games removed by `series-!started-game`, and keeps the feed
  sessions of multi-session files apart. 34,696 draft actions in total.
- Player-champion links come from `meta/rosters.csv` (active participants), joined by GRID ID, never by name.

## Roles

Roster order in the feed is not a reliable role order, so roles are inferred. Starting from each
champion's most common slot, the model alternates between (a) assigning each lineup's five players
to the five roles with the best one-to-one fit of player and champion role priors, and (b)
re-estimating those priors, until no assignment changes. Known players come out where expected
(Faker, Chovy and Caps mid; Keria and Mikyx support; Canyon, Oner and Blaber jungle, and so on).

## Fearless locks

Under hard Fearless every champion picked in earlier games of the series is unavailable to both
teams. `fearless-scout audit` checks this against the data: in every event, no later game in a
series repeats an earlier pick. Locked champions are removed from every prediction. Users can add
or remove locks by hand for other rule variants.

## Pick model

For player *p* in role *r*, as of time *t*:

\[ P(c \mid p) \propto \sum_{g < t} w(g)\,[p \text{ picked } c \text{ in } g] \; + \; \alpha \cdot M_r(c) \]

- \(w(g) = 2^{-(t - t_g)/h}\) is a recency weight with half-life *h* = 45 days, so last month's games
  outweigh last year's.
- \(M_r(c)\) is champion *c*'s recency-weighted share of picks in role *r* across all teams, with a
  7-day half-life to track patches. \(\alpha\) = 32 pseudo-games sets how much the meta counts
  against a player's own history.
- Locked and already-drafted champions get probability zero, and the rest is renormalised.

A champion's threat score is the sum of \(P(c \mid p)\) over the opponent's five players: the expected
number of their picks on it. Ban suggestions are the top threats. Each row shows the player most
likely to pick it and their record on it, or that the threat comes from the role meta alone.

The model uses only games that started before the moment being scouted. In series replay this is
the start of the selected game, so the board never sees the game it is predicting.

## Evaluation

`fearless-scout evaluate` replays every game in order. Before each game it predicts the top *k*
champions for each team using only earlier games, then measures recall: the share of that team's
five actual picks that appear in the top *k*. Three predictors are compared:

| Predictor | What it knows |
|---|---|
| Fearless-aware | Player histories plus role meta, locks removed |
| Ignores Fearless | The same model, without removing locks |
| Popularity baseline | The most-picked champions across all teams (7-day half-life), locks removed |

Parameters were tuned on games from 2025-04-01 to 2025-12-31 (a grid over the two half-lives and
\(\alpha\)) and then frozen. The table below is the held-out period, every game from 2026-01-01
(888 team-games):

| Recall | Fearless-aware | Ignores Fearless | Popularity |
|---|---|---|---|
| top 10, game 1 | 0.339 | 0.339 | 0.331 |
| top 10, games 2+ | **0.345** | 0.151 | 0.336 |
| top 10, all | **0.342** | 0.236 | 0.334 |
| top 5, all | **0.192** | 0.121 | 0.177 |

What this shows:

- **Fearless awareness is the large effect.** A scout that ignores locks loses more than half its
  recall from game 2 onward (0.345 down to 0.151), because its top suggestions are champions that
  can no longer be picked.
- **Player history adds a modest, consistent gain** over a strong patch-aware popularity baseline
  (about +1 point at top 10, +1.5 at top 5). Pro drafts are dominated by the current meta, and the
  tuning reflects that: the best setting leans heavily on the role meta.
- Exact pick prediction before the draft is inherently hard: the opponent's picks depend on our bans
  and their counter-picks, which no pre-draft model sees.

## Limitations

- Role inference can be wrong for flex picks and substitutes. It labels each player's role from their
  whole history, including games after the one being scored, so the backtest is leak-free for picks
  but not for these role labels (a player's role rarely changes, so the effect should be small).
- The roster for a game is the team's latest lineup before it, so a new substitute is not scouted
  until their first game.
- Side and filled roles only filter or re-rank the board; counter-picks and our own bans are not modelled.
- Teams with few recent games fall back mostly on the role meta, which the evidence column makes visible.
