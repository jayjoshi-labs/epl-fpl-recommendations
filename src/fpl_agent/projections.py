"""Combines projected points from several sources, without trusting any one of them.

Each number keeps its source, time and gameweek. A gameweek with too few independent sources is
reported as short, never filled in with a guess.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import fmean

from .matchup import Matchups
from .models import Bootstrap, Fixture, Player

FPL_SOURCE = "FPL"


@dataclass(frozen=True)
class ProjectionLimits:
    """The parts of config.yaml that projections use."""

    max_age_hours: float
    horizon: int
    min_sources: int
    not_independent: Sequence[Sequence[str]]
    disagreement_points: float


@dataclass(frozen=True)
class Projection:
    source: str
    captured_at: datetime
    player_id: int
    gameweek: int
    points: float
    minutes: float | None = None


@dataclass(frozen=True)
class GameweekProjection:
    points: float | None  # None if no source covers it
    minutes: float | None
    by_source: dict[str, float]  # one entry per independent source
    matches: int

    @property
    def is_blank(self) -> bool:
        return self.matches == 0


@dataclass
class ProjectionSet:
    gameweeks: list[int]  # the planning horizon
    min_sources: int
    disagreement_points: float
    players: dict[int, dict[int, GameweekProjection]]
    sources: dict[str, datetime]  # each accepted source and its oldest number
    notes: list[str] = field(default_factory=list)

    def total(self, player_id: int) -> float | None:
        """Points over the horizon, or None if any gameweek has no projection."""
        points = [week.points for week in self.players[player_id].values()]
        return None if None in points else sum(points)

    def short_gameweeks(self, player_id: int) -> list[int]:
        """Gameweeks with too few independent sources to support a transfer."""
        return [
            gameweek
            for gameweek, week in self.players[player_id].items()
            if not week.is_blank and len(week.by_source) < self.min_sources
        ]

    def transfer_problems(self, players: dict[int, Player], ids: Iterable[int]) -> list[str]:
        """Why these players cannot be compared for a transfer. Empty means they can."""
        return [
            f"{players[player_id].web_name} has fewer than {self.min_sources} projection sources "
            f"for {', '.join(f'GW{gameweek}' for gameweek in short)}"
            for player_id in ids
            if (short := self.short_gameweeks(player_id))
        ]

    def disagreements(self, player_id: int) -> list[str]:
        lines = []
        for gameweek, week in self.players[player_id].items():
            values = week.by_source.values()
            if values and round(max(values) - min(values), 6) >= self.disagreement_points:
                detail = ", ".join(f"{name} {value:.1f}" for name, value in week.by_source.items())
                lines.append(f"GW{gameweek}: {detail}")
        return lines


def fpl_projections(
    feed: Bootstrap, fixtures: Sequence[Fixture], as_of: datetime, next_gameweek: int
) -> list[Projection]:
    """One source built on FPL's data. It covers the next gameweek only.

    It counts the opponent and venue where there is enough data, and is FPL's ep_next otherwise.

    Just after a deadline the feed can still point at the old gameweek, so its marker must agree.
    """
    if [event.id for event in feed.events if event.is_next] != [next_gameweek]:
        return []
    matchups = Matchups(fixtures)
    found = []
    for player in feed.elements:
        if player.ep_next is None:
            continue
        points = matchups.points(player, next_gameweek)
        found.append(
            Projection(
                FPL_SOURCE,
                as_of,
                player.id,
                next_gameweek,
                player.ep_next if points is None else points,
            )
        )
    return found


def combine(
    feed: Bootstrap,
    fixtures: Sequence[Fixture],
    typed: Sequence[Projection],
    fpl_as_of: datetime,
    limits: ProjectionLimits,
    now: datetime,
) -> ProjectionSet:
    gameweeks = [event.id for event in feed.upcoming_gameweeks(now)[: limits.horizon]]
    if not gameweeks:
        raise ValueError("no gameweeks are left this season")
    notes = []
    official = fpl_projections(feed, fixtures, fpl_as_of, gameweeks[0])
    if not official:
        notes.append("FPL's own projection left out: the feed has not moved to the next gameweek")

    accepted = official + _accept(typed, feed, gameweeks, limits, now, notes)
    groups = {name.casefold(): group[0] for group in limits.not_independent for name in group}

    numbers: dict[tuple[int, int], dict[str, list[Projection]]] = {}
    sources: dict[str, datetime] = {}
    for item in accepted:
        group = groups.get(item.source.casefold(), item.source)
        numbers.setdefault((item.player_id, item.gameweek), {}).setdefault(group, []).append(item)
        sources[item.source] = min(sources.get(item.source, item.captured_at), item.captured_at)

    matches: dict[tuple[int, int | None], int] = {}
    for fixture in fixtures:
        for club in (fixture.team_h, fixture.team_a):
            matches[club, fixture.event] = matches.get((club, fixture.event), 0) + 1

    players = {
        player.id: {
            gameweek: _merge(
                numbers.get((player.id, gameweek), {}), matches.get((player.team, gameweek), 0)
            )
            for gameweek in gameweeks
        }
        for player in feed.elements
    }
    notes += _doubtful_numbers(feed, accepted, matches, gameweeks[0])
    return ProjectionSet(
        gameweeks, limits.min_sources, limits.disagreement_points, players, sources, notes
    )


def _accept(
    typed: Sequence[Projection],
    feed: Bootstrap,
    gameweeks: list[int],
    limits: ProjectionLimits,
    now: datetime,
    notes: list[str],
) -> list[Projection]:
    """Drop numbers that are too old, from the future, or outside the horizon, and say so."""
    locked = feed.last_locked_gameweek(now)
    accepted = []
    rejected: dict[tuple[str, str], int] = {}
    for item in typed:
        if item.captured_at > now:
            reason = "their time is in the future"
        elif locked and item.captured_at <= locked.deadline_time:
            reason = f"they are from before the GW{locked.id} deadline"
        elif now - item.captured_at > timedelta(hours=limits.max_age_hours):
            reason = f"they are more than {limits.max_age_hours:g} hours old"
        elif item.gameweek not in gameweeks:
            reason = f"they are outside GW{gameweeks[0]} to GW{gameweeks[-1]}"
        else:
            accepted.append(item)
            continue
        rejected[item.source, reason] = rejected.get((item.source, reason), 0) + 1
    notes += [
        f"{source}: {count} numbers left out because {reason}"
        for (source, reason), count in rejected.items()
    ]
    return accepted


def _merge(by_group: dict[str, list[Projection]], matches: int) -> GameweekProjection:
    """Average inside each group first, so linked sources get one vote between them."""
    if matches == 0:
        return GameweekProjection(0.0, 0.0, {}, 0)
    points = {name: fmean(item.points for item in items) for name, items in by_group.items()}
    minutes = [
        fmean(known)
        for items in by_group.values()
        if (known := [item.minutes for item in items if item.minutes is not None])
    ]
    return GameweekProjection(
        points=fmean(points.values()) if points else None,
        minutes=fmean(minutes) if minutes else None,
        by_source=points,
        matches=matches,
    )


def _doubtful_numbers(
    feed: Bootstrap,
    accepted: Sequence[Projection],
    matches: dict[tuple[int, int | None], int],
    next_gameweek: int,
) -> list[str]:
    """Points for someone who cannot play suggest the source is out of date."""
    players = {player.id: player for player in feed.elements}
    notes = []
    for item in accepted:
        player = players[item.player_id]
        if item.source == FPL_SOURCE or item.points <= 0:
            continue
        if not matches.get((player.team, item.gameweek)):
            notes.append(
                f"{item.source} gives {player.web_name} {item.points:.1f} in GW{item.gameweek}, "
                "but his club has no match. Counted as 0"
            )
        elif item.gameweek == next_gameweek and (
            player.chance_of_playing_next_round == 0 or player.status in "isun"
        ):
            notes.append(
                f"{item.source} gives {player.web_name} {item.points:.1f} in GW{item.gameweek}, "
                f"but he is {player.flag_text}"
            )
    return notes
