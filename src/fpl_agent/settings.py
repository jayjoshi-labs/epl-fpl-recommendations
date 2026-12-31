"""Reads config.yaml and the team ID. Run from a checkout, so both sit at the repository root."""

import os
from pathlib import Path

import yaml

from .advice import AdviceLimits
from .projections import ProjectionLimits
from .rules import Limits

ROOT = Path(__file__).resolve().parents[2]


def limits(path: Path = ROOT / "config.yaml") -> Limits:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    max_age = config["data"]["max_age_hours"]
    if isinstance(max_age, bool) or not isinstance(max_age, int | float) or max_age <= 0:
        raise ValueError(f"data.max_age_hours must be a positive number, got {max_age!r}")
    return Limits(
        max_age_hours=max_age,
        max_free_transfers=config["transfers"]["max_saved_free_transfers"],
        always_flag=tuple(config["recommendations"]["always_flag"]),
    )


def projection_limits(path: Path = ROOT / "config.yaml") -> ProjectionLimits:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    horizon = config["planning"]["horizon_gameweeks"]
    sources = config["data"]["min_projection_sources"]
    for label, value in (("horizon_gameweeks", horizon), ("min_projection_sources", sources)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{label} in config.yaml must be a positive whole number")
    return ProjectionLimits(
        max_age_hours=limits(path).max_age_hours,
        horizon=horizon,
        min_sources=sources,
        not_independent=config["projections"]["not_independent"],
        disagreement_points=config["projections"]["disagreement_points"],
    )


def advice_limits(path: Path = ROOT / "config.yaml") -> AdviceLimits:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    captain, advice = config["captain"], config["recommendations"]
    return AdviceLimits(
        min_gain=advice["min_transfer_gain_over_horizon"],
        captain_tie=captain["tie_margin_points"],
        min_start_chance=captain["min_start_chance"],
        opponent_weight=captain["opponent_weight"],
        opponent_limit=captain["opponent_limit"],
        transfer_tie=config["transfers"]["tie_margin_points"],
        starters_out_for_hit=advice["points_hits"]["starters_out"],
    )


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
