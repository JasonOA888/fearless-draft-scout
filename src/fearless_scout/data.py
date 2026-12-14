"""Locating the GRID data clone and reading its index tables."""

from __future__ import annotations

import csv
import os
from pathlib import Path

ENV_VAR = "STL_DATA_DIR"
DEFAULT_DIR = Path("..") / "stl-hackathon-2026-grid-starter"


def data_dir(explicit: str | os.PathLike | None = None) -> Path:
    path = Path(explicit or os.environ.get(ENV_VAR) or DEFAULT_DIR).expanduser().resolve()
    if not (path / "lol" / "series.csv").is_file():
        raise FileNotFoundError(
            f"GRID data not found at {path}. Clone "
            "https://github.com/cloud9esports/stl-hackathon-2026-grid-starter next to this "
            f"project or set {ENV_VAR}."
        )
    return path


def cache_dir(explicit: str | os.PathLike | None = None) -> Path:
    path = Path(explicit or os.environ.get("FDS_CACHE_DIR") or ".cache").resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_csv(path: Path, title: str | None = "lol") -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if title is not None and rows and "title" in rows[0]:
        rows = [r for r in rows if r["title"] == title]
    return rows


def open_text(path: Path):
    try:
        from compression import zstd  # type: ignore[import-not-found]

        return zstd.open(path, "rt", encoding="utf-8")
    except ImportError:
        import zstandard

        return zstandard.open(path, "rt", encoding="utf-8")
