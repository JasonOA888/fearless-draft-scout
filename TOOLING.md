# Tooling

> **Draft.** This file is completed as the project moves into JetBrains tools. It must stay accurate:
> it records which tools produced which parts of the project.

## Phase 1: before JetBrains (December 2026)

The first version was written without any JetBrains tool, because no JetBrains account was set up yet.

- **Idea and scope:** Jason Li chose Category 2 and the Fearless Draft organizer and opponent
  pick/ban scout concept.
- **Implementation:** Devin, an AI software engineering agent by Cognition, wrote the first version
  of the code, tests and documentation from that brief, working in a plain shell on a Linux VM:
  - the feed extractor (`extract.py`), data model and role inference (`model.py`, `roles.py`),
  - the pick model, team profiles and draft board (`scout.py`),
  - the leak-free backtest and Fearless audit (`evaluate.py`),
  - the local web app (`server.py`, `static/`), the CLI and the test suite,
  - the parameter search behind the defaults in METHODOLOGY.md.
- **Data handling:** the GRID data stays in a separate local clone. Derived data goes to a
  git-ignored `.cache/` directory, and staged files are checked before each commit.

## Phase 2: JetBrains

From 13 December 2026 the project is developed in PyCharm 2026.3.1 (30-day Pro trial), signed in
to Jason Li's JetBrains account, with Junie (Junie Lite, the free tier) as the coding agent.
Devin still directs the work through the IDE, and every Junie change is reviewed before commit.
The `.idea/` project files are committed; per-user IDE state is git-ignored.

| Feature | Tool | What it contributed |
| --- | --- | --- |
| Side-specific first-phase priorities in team profiles (`scout.py`, `app.js`, tests) | Junie in PyCharm | Implemented the blue/red first-phase ban and pick aggregates, the UI cards and 3 tests from a written task; ran the test suite through PyCharm with per-command approval |
| Opponent-side ban targets on the draft board (`scout.py`, `server.py`, `index.html`, `app.js`, tests) | Junie in PyCharm | Factored the first-phase counts into a shared helper, added the `opp_side` option, first-phase pick shares and side-weighted ban targets, the side selector and 3 tests, keeping the backtested ban ranking unchanged |
| Role-aware second-phase bans (`scout.py`, `server.py`, `index.html`, `app.js`, `style.css`, tests) | Junie in PyCharm | Added the `opp_filled_roles` option that drops opponents who have already picked from both ban rankings, the role checkboxes and 2 tests, with unchanged output when no role is filled |
| Coach prep sheet (`scout.py`, `server.py`, `index.html`, `app.js`, `README.md`, tests) | Junie in PyCharm | Added `Scout.prep_sheet`, the `/api/prep` endpoint, the **Copy prep sheet** button, a README section and 3 tests; the sheet reuses the board and profile and shows a sample size for every number |
| Code review fixes (static path check, replay lock reset, Fearless depth half-life, methodology limitations) | Devin from a shell, after Devin Review on the pull request | Small fixes to findings from an automated review; not written in a JetBrains tool |

## AI data settings

The GRID data license requires turning on any no-training or no-retention option an AI tool offers.

- **PyCharm / Junie:** Settings > Appearance & Behavior > System Settings > Data Sharing:
  "Send detailed code-related data" (used for model training) is off, and automatic error reports
  and anonymous usage statistics are off.
- **Junie tasks** tell the agent not to open, copy or print GRID data files; it works on code and
  synthetic test fixtures only.
