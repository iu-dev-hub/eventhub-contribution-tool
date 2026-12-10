"""Role periods from the config folder (REQ-8.1).

Each period has its own dates and its own role column in the student list, because the
roles change at every role period. Periods are added or removed by editing the file.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from pathlib import Path

from contribution_tool.github_api import default_token_file

PERIODS_FILE = "periods.toml"
MAX_NAME = 20  # the name is part of Excel sheet names, which allow at most 31 characters
NOT_IN_SHEET_NAMES = frozenset("[]:*?/\\")
KEYS = ("name", "start", "end", "role_column")
EXAMPLE = """
  [[period]]
  name = "D1"
  start = 2026-09-29
  end = 2026-11-02
  role_column = "rol_d1"
"""


@dataclass(frozen=True)
class RolePeriod:
    name: str
    start: date
    end: date
    role_column: str


def periods_file() -> Path:
    """The periods live next to the GitHub token, outside the repository."""
    return default_token_file().parent / PERIODS_FILE


def load_periods(path: str | Path) -> list[RolePeriod]:
    """Read and check the periods; they are returned in date order."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Write one block per role period:{EXAMPLE}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{path}: {error}") from None
    blocks = data.get("period")
    if not isinstance(blocks, list) or not blocks:
        raise ValueError(f"{path} has no [[period]] block. Example:{EXAMPLE}")

    periods = [_period(block, number) for number, block in enumerate(blocks, 1)]
    names = [period.name.lower() for period in periods]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ValueError(f"Period names must be different: {', '.join(repeated)}")
    periods.sort(key=lambda period: period.start)
    for before, after in pairwise(periods):
        if after.start <= before.end:
            raise ValueError(f"Periods {before.name} and {after.name} overlap")
    return periods


def _period(block: object, number: int) -> RolePeriod:
    if not isinstance(block, dict):
        raise ValueError(f"Period {number} must be a [[period]] block")
    missing = [key for key in KEYS if key not in block]
    if missing:
        raise ValueError(f"Period {number} is missing: {', '.join(missing)}")
    name = str(block["name"]).strip()
    if not name or len(name) > MAX_NAME or NOT_IN_SHEET_NAMES & set(name):
        raise ValueError(
            f"Period {number}: the name must have 1 to {MAX_NAME} characters, without []:*?/\\"
        )
    start = _day(block["start"], name, "start")
    end = _day(block["end"], name, "end")
    if start > end:
        raise ValueError(f"Period {name} ends before it starts")
    role_column = str(block["role_column"]).strip().lower()
    if not role_column:
        raise ValueError(f"Period {name}: role_column is empty")
    return RolePeriod(name, start, end, role_column)


def _day(value: object, name: str, key: str) -> date:
    """A TOML date (2026-09-29) or the same text in quotes; a date with a time is refused."""
    if type(value) is date:
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            pass
    raise ValueError(f"Period {name}: {key} must be a date like 2026-09-29")
