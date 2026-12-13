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

*To be written once work moves into JetBrains tools. Planned:*

- Open the project in PyCharm and use its inspections, debugger and test runner on the pipeline
  and the backtest.
- Use Junie or JetBrains Air for the next features (draft-phase context, side selection), with the
  `.idea/`, `.junie/` or `.air/` project files committed as evidence.
- Record here, per feature, which tool was used and what it contributed.

## AI data settings

The GRID data license requires turning on any no-training or no-retention option an AI tool offers.
*To confirm and list per tool before submission.*
