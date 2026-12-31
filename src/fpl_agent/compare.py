"""Player numbers for a side-by-side comparison, from the FPL feed."""

from collections.abc import Sequence
from dataclasses import dataclass

from .models import Player, PlayerSummary

RECENT = 8  # matches


@dataclass(frozen=True)
class Comparison:
    title: str
    verdict: str
    notes: Sequence[tuple[int, str]]  # player ID and what to say about them


@dataclass(frozen=True)
class Compared:
    player: Player
    note: str
    season_rate: float  # expected goals plus assists for every 90 minutes
    recent_rate: float


def rate(goals: float, assists: float, minutes: int) -> float:
    return (goals + assists) * 90 / minutes if minutes else 0.0


def compared(player: Player, summary: PlayerSummary, note: str) -> Compared:
    recent = sorted(summary.history, key=lambda match: match.kickoff_time)[-RECENT:]
    return Compared(
        player,
        note,
        rate(player.expected_goals, player.expected_assists, player.minutes),
        rate(
            sum(match.expected_goals for match in recent),
            sum(match.expected_assists for match in recent),
            sum(match.minutes for match in recent),
        ),
    )
