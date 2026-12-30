"""Reads config.yaml and the team ID. Run from a checkout, so both sit at the repository root."""

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def max_age_hours(path: Path = ROOT / "config.yaml") -> float:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))["data"]["max_age_hours"]
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        raise ValueError(f"data.max_age_hours must be a positive number, got {value!r}")
    return value


def team_id(env_file: Path = ROOT / ".env") -> int | None:
    """FPL_TEAM_ID from the environment, then from .env. None if it is not set."""
    value = os.environ.get("FPL_TEAM_ID", "")
    if not value and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, rest = line.partition("=")
            if key.strip() == "FPL_TEAM_ID":
                value = rest
    value = value.strip().strip("\"'")
    if not value:
        return None
    if not value.isdecimal() or int(value) < 1:
        raise ValueError("FPL_TEAM_ID must be a positive whole number")
    return int(value)
