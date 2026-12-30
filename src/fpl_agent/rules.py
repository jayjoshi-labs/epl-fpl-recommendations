"""FPL rules and the checks a plan must pass before it is recommended.

Everything here is plain arithmetic on validated data: no network, no files, no clock.
Money is in tenths of a million, as whole numbers.
"""

import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .models import POSITIONS, SQUAD_SIZE, Bootstrap, ChipPlay, Player, format_price

SQUAD_SHAPE = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
LINEUP_MIN = {"GK": 1, "DEF": 3, "MID": 2, "FWD": 1}
LINEUP_MAX = {"GK": 1, "DEF": 5, "MID": 5, "FWD": 3}
LINEUP_SIZE = 11
CLUB_LIMIT = 3
HIT_POINTS = 4
SELL_ON_SHARE = 0.5
CHIPS = {
    "wildcard": "Wildcard",
    "freehit": "Free Hit",
    "bboost": "Bench Boost",
    "3xc": "Triple Captain",
}
UNLIMITED_TRANSFER_CHIPS = {"wildcard", "freehit"}


@dataclass(frozen=True)
class TeamState:
    """Jay's team right now, as he confirmed it."""

    gameweek: int
    confirmed_at: datetime
    bank: int
    free_transfers: int
    selling_prices: dict[int, int]  # player id to selling price, one entry per owned player


@dataclass(frozen=True)
class Transfer:
    out: int
    into: int


@dataclass(frozen=True)
class Plan:
    transfers: Sequence[Transfer]
    chip: str | None
    starting: Sequence[int]
    bench: Sequence[int]  # in substitution order
    captain: int
    vice_captain: int


@dataclass(frozen=True)
class Limits:
    """The parts of config.yaml that the checks use."""

    max_age_hours: float
    max_free_transfers: int
    always_flag: Sequence[str]


@dataclass
class Verdict:
    problems: list[str] = field(default_factory=list)  # any one of these means no transfer
    flags: list[str] = field(default_factory=list)  # allowed, but Jay must see them
    notes: list[str] = field(default_factory=list)
    free_transfers_used: int = 0
    points_cost: int = 0
    next_free_transfers: int | None = None  # None when a chip keeps the saved transfers
    bank_after: int | None = None  # None when the transfers themselves are invalid

    @property
    def ok(self) -> bool:
        return not self.problems


def selling_price(bought_at: int, now_cost: int) -> int:
    """Half of any rise is kept, rounded down to 0.1m. A fall is taken in full."""
    return min(now_cost, bought_at + max(now_cost - bought_at, 0) // 2)


def transfer_cost(count: int, free_transfers: int, chip: str | None) -> tuple[int, int]:
    """Free transfers used and points lost."""
    if chip in UNLIMITED_TRANSFER_CHIPS:
        return 0, 0
    used = min(count, free_transfers)
    return used, HIT_POINTS * (count - used)


def simplify_name(name: str) -> str:
    """Lets 'Odegaard' match 'Ødegaard' and 'Gross' match 'Groß'."""
    folded = name.casefold().replace("ø", "o").replace("ı", "i").replace("ł", "l")
    letters = unicodedata.normalize("NFKD", folded)
    return " ".join("".join(c for c in letters if not unicodedata.combining(c)).split())


def check_plan(
    feed: Bootstrap,
    team: TeamState,
    plan: Plan,
    limits: Limits,
    now: datetime,
    chips_played: Sequence[ChipPlay] | None,
) -> Verdict:
    """Run every check and collect every failure. chips_played is None if it is not known."""
    players = {player.id: player for player in feed.elements}
    verdict = Verdict()
    verdict.problems += rule_changes(feed, limits)
    verdict.problems += team_problems(feed, players, team, limits, now)

    count = len(plan.transfers)
    used, cost = transfer_cost(count, team.free_transfers, plan.chip)
    verdict.free_transfers_used, verdict.points_cost = used, cost
    if plan.chip not in UNLIMITED_TRANSFER_CHIPS:
        left = team.free_transfers - used
        verdict.next_free_transfers = min(left + 1, limits.max_free_transfers)

    squad = set(team.selling_prices)
    problems = transfer_problems(players, team, plan.transfers)
    verdict.problems += problems
    if not problems:
        outgoing = {transfer.out for transfer in plan.transfers}
        incoming = {transfer.into for transfer in plan.transfers}
        squad = squad - outgoing | incoming
        verdict.bank_after = (
            team.bank
            + sum(team.selling_prices[player] for player in outgoing)
            - sum(players[player].now_cost for player in incoming)
        )
        if verdict.bank_after < 0:
            verdict.problems.append(f"over budget by {format_price(-verdict.bank_after)}")
        verdict.problems += shape_problems(players, squad)
        crowded = club_problems(feed, players, squad)
        # A real-life move can leave a team over the limit. FPL allows that until a transfer.
        (verdict.problems if count else verdict.notes).extend(crowded)
        verdict.problems += lineup_problems(players, squad, plan)

    verdict.problems += chip_problems(feed, plan.chip, team.gameweek, chips_played)
    verdict.flags = plan_flags(players, plan, cost, limits)
    known = {simplify_name(player.web_name) for player in feed.elements}
    for rule in limits.always_flag:
        name = rule.removeprefix("selling ")
        if name != rule and simplify_name(name) not in known:
            verdict.notes.append(f"config.yaml flags {rule!r}, but no player has that name")
    return verdict


def rule_changes(feed: Bootstrap, limits: Limits) -> list[str]:
    """Compare the rules built in here with the ones FPL publishes."""
    settings = feed.game_settings
    pairs = [
        ("squad size", SQUAD_SIZE, settings.squad_squadsize),
        ("lineup size", LINEUP_SIZE, settings.squad_squadplay),
        ("players per club", CLUB_LIMIT, settings.squad_team_limit),
        ("sell-on share", SELL_ON_SHARE, settings.transfers_sell_on_fee),
        ("selling at purchase price", False, settings.element_sell_at_purchase_price),
        ("saved free transfers", limits.max_free_transfers, settings.max_extra_free_transfers + 1),
    ]
    published = {POSITIONS.get(kind.id, str(kind.id)): kind for kind in feed.element_types}
    pairs.append(("positions", sorted(SQUAD_SHAPE), sorted(published)))
    for position, kind in published.items():
        if position in SQUAD_SHAPE:
            pairs += [
                (f"{position} in a squad", SQUAD_SHAPE[position], kind.squad_select),
                (f"fewest {position} in a lineup", LINEUP_MIN[position], kind.squad_min_play),
                (f"most {position} in a lineup", LINEUP_MAX[position], kind.squad_max_play),
            ]
    return [
        f"FPL's rules differ from ours on {label}: ours {ours}, FPL {theirs}"
        for label, ours, theirs in pairs
        if ours != theirs
    ]


def team_problems(
    feed: Bootstrap, players: dict[int, Player], team: TeamState, limits: Limits, now: datetime
) -> list[str]:
    problems = []
    upcoming = feed.upcoming_gameweeks(now)
    if not upcoming:
        problems.append("no deadlines are left this season")
    elif team.gameweek != upcoming[0].id:
        problems.append(f"team is for GW{team.gameweek}, but GW{upcoming[0].id} is next")

    locked = feed.last_locked_gameweek(now)
    if team.confirmed_at > now:
        problems.append("the team's confirmed_at time is in the future")
    elif locked and team.confirmed_at <= locked.deadline_time:
        problems.append(f"team not confirmed since the GW{locked.id} deadline. Confirm with Jay")
    elif now - team.confirmed_at > timedelta(hours=limits.max_age_hours):
        problems.append(
            f"team was confirmed more than {limits.max_age_hours:g} hours ago. Confirm with Jay"
        )

    if not 0 <= team.free_transfers <= limits.max_free_transfers:
        problems.append(
            f"{team.free_transfers} free transfers is not between 0 and {limits.max_free_transfers}"
        )
    if team.bank < 0:
        problems.append("bank is below zero")
    for player_id, price in team.selling_prices.items():
        player = players[player_id]
        if not 0 < price <= player.now_cost:
            problems.append(
                f"{player.web_name} cannot sell for {format_price(price)} "
                f"when the price is {format_price(player.now_cost)}"
            )
    return problems


def transfer_problems(
    players: dict[int, Player], team: TeamState, transfers: Sequence[Transfer]
) -> list[str]:
    problems = []
    outgoing = [transfer.out for transfer in transfers]
    incoming = [transfer.into for transfer in transfers]
    for player_id in _repeated(outgoing):
        problems.append(f"{players[player_id].web_name} is sold twice")
    for player_id in _repeated(incoming):
        problems.append(f"{players[player_id].web_name} is bought twice")
    for player_id in outgoing:
        if player_id not in team.selling_prices:
            problems.append(f"{players[player_id].web_name} is not in the squad to sell")
    for player_id in incoming:
        if player_id in team.selling_prices:
            problems.append(f"{players[player_id].web_name} is already in the squad")
        elif not players[player_id].can_select:
            problems.append(f"{players[player_id].web_name} cannot be bought in FPL")
    return problems


def shape_problems(players: dict[int, Player], squad: Iterable[int]) -> list[str]:
    counts = Counter(players[player_id].position for player_id in squad)
    return [
        f"squad has {counts[position]} {position}, needs {needed}"
        for position, needed in SQUAD_SHAPE.items()
        if counts[position] != needed
    ]


def club_problems(feed: Bootstrap, players: dict[int, Player], squad: Iterable[int]) -> list[str]:
    counts = Counter(players[player_id].team for player_id in squad)
    return [
        f"squad has {counts[club.id]} players from {club.name}, limit {CLUB_LIMIT}"
        for club in feed.teams
        if counts[club.id] > CLUB_LIMIT
    ]


def lineup_problems(players: dict[int, Player], squad: set[int], plan: Plan) -> list[str]:
    problems = []
    if len(plan.starting) != LINEUP_SIZE:
        problems.append(f"lineup has {len(plan.starting)} starters, needs {LINEUP_SIZE}")
    named = [*plan.starting, *plan.bench]
    for player_id in _repeated(named):
        problems.append(f"{players[player_id].web_name} is in the lineup or bench twice")
    for player_id in sorted(set(named) - squad):
        problems.append(f"{players[player_id].web_name} is in the lineup or bench but not owned")
    for player_id in sorted(squad - set(named)):
        problems.append(f"{players[player_id].web_name} is missing from the lineup and bench")

    counts = Counter(players[player_id].position for player_id in plan.starting)
    for position in SQUAD_SHAPE:
        low, high = LINEUP_MIN[position], LINEUP_MAX[position]
        if not low <= counts[position] <= high:
            needs = f"exactly {low}" if low == high else f"{low} to {high}"
            problems.append(f"lineup has {counts[position]} {position}, needs {needs}")

    for label, player_id in (("captain", plan.captain), ("vice-captain", plan.vice_captain)):
        if player_id not in plan.starting:
            problems.append(f"{label} {players[player_id].web_name} is not in the starting 11")
    if plan.captain == plan.vice_captain:
        problems.append("captain and vice-captain are the same player")
    return problems


def chip_problems(
    feed: Bootstrap, chip: str | None, gameweek: int, played: Sequence[ChipPlay] | None
) -> list[str]:
    if chip is None:
        return []
    if chip not in CHIPS:
        return [f"unknown chip {chip}"]
    name = CHIPS[chip]
    windows = [
        window
        for window in feed.chips
        if window.name == chip and window.start_event <= gameweek <= window.stop_event
    ]
    if not windows:
        return [f"{name} cannot be played in GW{gameweek}"]
    if played is None:
        return [f"cannot tell if {name} is still available without the FPL team ID"]
    this_week = [CHIPS.get(play.name, play.name) for play in played if play.event == gameweek]
    if this_week:
        return [f"{this_week[0]} is already played in GW{gameweek}, and only one chip is allowed"]
    for window in windows:
        uses = sum(
            play.name == chip and window.start_event <= play.event <= window.stop_event
            for play in played
        )
        if uses < window.number:
            return []
    return [f"{name} is already used for GW{windows[0].start_event} to GW{windows[0].stop_event}"]


def plan_flags(
    players: dict[int, Player], plan: Plan, points_cost: int, limits: Limits
) -> list[str]:
    flags = []
    sold = {simplify_name(players[transfer.out].web_name) for transfer in plan.transfers}
    for rule in limits.always_flag:
        if rule == "points hit":
            if points_cost:
                flags.append(f"Points hit: -{points_cost}. Show the no-hit option too")
        elif rule == "chip":
            if plan.chip:
                flags.append(f"Chip: {CHIPS.get(plan.chip, plan.chip)}")
        elif rule.startswith("selling "):
            name = rule.removeprefix("selling ")
            if simplify_name(name) in sold:
                flags.append(f"Selling {name}")
        else:
            raise ValueError(f"always_flag in config.yaml has an unknown rule: {rule!r}")
    for transfer in plan.transfers:
        player = players[transfer.into]
        if player.is_flagged:
            flags.append(f"Buying {player.web_name}, who is {player.flag_text}")
    for label, player_id in (("Captain", plan.captain), ("Vice-captain", plan.vice_captain)):
        if players[player_id].is_flagged:
            flags.append(f"{label} {players[player_id].web_name} is {players[player_id].flag_text}")
    return flags


def _repeated(values: Iterable[int]) -> list[int]:
    return [value for value, count in Counter(values).items() if count > 1]
