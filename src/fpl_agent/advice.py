"""Turns checked data into one recommendation: transfers, lineup, captain and bench.

All of it is arithmetic. Every plan goes through rules.check_plan before it is shown.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from .models import Bootstrap, ChipPlay, Fixture, Player, format_price
from .projections import FPL_SOURCE, ProjectionSet
from .rules import (
    CLUB_LIMIT,
    HIT_POINTS,
    LINEUP_MAX,
    LINEUP_MIN,
    LINEUP_SIZE,
    Limits,
    Plan,
    TeamState,
    Transfer,
    Verdict,
    check_plan,
)

FORMATIONS = [
    {"GK": 1, "DEF": d, "MID": m, "FWD": LINEUP_SIZE - 1 - d - m}
    for d in range(LINEUP_MIN["DEF"], LINEUP_MAX["DEF"] + 1)
    for m in range(LINEUP_MIN["MID"], LINEUP_MAX["MID"] + 1)
    if LINEUP_MIN["FWD"] <= LINEUP_SIZE - 1 - d - m <= LINEUP_MAX["FWD"]
]
MIN_MATCHES = 5  # a club needs this many results before its goals say much
BEAM = 20  # partial transfer plans kept at each step
BAN_YELLOWS, BAN_LAST_GAMEWEEK = 5, 19  # five bookings by the 19th match is a one-match ban


@dataclass(frozen=True)
class AdviceLimits:
    """The parts of config.yaml that shape a recommendation."""

    min_gain: float
    captain_tie: float
    min_start_chance: float
    transfer_tie: float
    starters_out_for_hit: int
    opponent_weight: float
    opponent_limit: float


@dataclass(frozen=True)
class WatchedMove:
    out: int
    into: int
    when: str
    only_if: str


@dataclass(frozen=True)
class WatchResult:
    move: WatchedMove
    next_points_change: float | None
    problems: list[str]
    waits: list[str]


@dataclass
class Advice:
    gameweek: int
    deadline: datetime
    plan: Plan
    verdict: Verdict
    gain: float | None  # over the horizon against holding, or None if it cannot be worked out
    reasons: list[str]
    risk: str
    waits: list[str] = field(default_factory=list)  # matches to sit through before moving
    hit_option: tuple[Plan, float] | None = None  # shown beside the main plan, never instead
    keepers: list[int] = field(default_factory=list)
    near_ban: list[int] = field(default_factory=list)
    watch: list[WatchResult] = field(default_factory=list)


def is_out(player: Player) -> bool:
    return player.chance_of_playing_next_round == 0 or player.status in "isun"


class Adviser:
    def __init__(
        self,
        feed: Bootstrap,
        fixtures: Sequence[Fixture],
        team: TeamState,
        projections: ProjectionSet,
        limits: Limits,
        advice_limits: AdviceLimits,
        now: datetime,
        chips_played: Sequence[ChipPlay] | None,
    ):
        self.feed, self.fixtures, self.team = feed, fixtures, team
        self.projections, self.limits, self.config = projections, limits, advice_limits
        self.now, self.chips_played = now, chips_played
        self.players = {player.id: player for player in feed.elements}
        self.next = feed.upcoming_gameweeks(now)[0]
        self.owned = frozenset(team.selling_prices)
        self.chosen_captain: int | None = None  # the owner's pick, if he made one
        self.results = [
            match
            for match in fixtures
            if (match.finished or match.finished_provisional)
            and match.team_h_score is not None
            and match.team_a_score is not None
        ]

    def points(self, player_id: int, gameweek: int) -> float:
        """Projected points. Someone ruled out scores 0 next, whatever a source says."""
        if gameweek == self.next.id and is_out(self.players[player_id]):
            return 0.0
        return self.projections.players[player_id][gameweek].points or 0.0

    def start_chance(self, player_id: int) -> float:
        player = self.players[player_id]
        week = self.projections.players[player_id][self.next.id]
        if is_out(player) or week.is_blank:
            return 0.0
        chance = player.chance_of_playing_next_round
        if chance is None:
            # A doubt with no percentage is unknown, so it is too risky for the armband.
            chance = 50 if player.status == "d" else 100
        if week.minutes is None:
            return chance / 100
        return min(chance / 100, week.minutes / (90 * week.matches), 1.0)

    def opponent_factor(self, player_id: int) -> float:
        """How much the next opponent and venue should move a projection that ignores them.

        Attackers gain when the opponent concedes a lot, defenders when it scores little. Both are
        measured against the average goals for that venue. 1.0 means no change.
        """
        player = self.players[player_id]
        week = self.projections.players[player_id][self.next.id]
        matches = self.matches(player_id, self.next.id)
        if not matches or not self.results or not set(week.by_source) <= {FPL_SOURCE}:
            return 1.0
        home = sum(match.team_h_score for match in self.results) / len(self.results)
        away = sum(match.team_a_score for match in self.results) / len(self.results)
        average = (home + away) / 2
        if not average:
            return 1.0
        changes = []
        for match in matches:
            at_home = match.team_h == player.team
            rival = match.team_a if at_home else match.team_h
            goals = [
                (m.team_h_score, m.team_a_score)
                if m.team_h == rival
                else (m.team_a_score, m.team_h_score)
                for m in self.results
                if rival in (m.team_h, m.team_a)
            ]
            if len(goals) < MIN_MATCHES:
                changes.append(0.0)
                continue
            if player.position in ("MID", "FWD"):
                conceded = sum(against for _, against in goals) / len(goals)
                change = conceded * (home if at_home else away) / average**2 - 1
            else:
                scored = sum(made for made, _ in goals) / len(goals)
                change = 1 - scored * (away if at_home else home) / average**2
            most = self.config.opponent_limit
            changes.append(max(-most, min(most, change * self.config.opponent_weight)))
        return 1 + sum(changes) / len(changes)

    def captain_score(self, player_id: int) -> float:
        """Projected points, times the chance to start, with the opponent counted."""
        return (
            self.points(player_id, self.next.id)
            * self.start_chance(player_id)
            * self.opponent_factor(player_id)
        )

    def best_eleven(self, squad: Iterable[int], gameweek: int) -> list[int]:
        ranked: dict[str, list[int]] = {position: [] for position in LINEUP_MIN}
        for player_id in sorted(squad, key=lambda item: (-self.points(item, gameweek), item)):
            ranked[self.players[player_id].position].append(player_id)
        options = [
            [
                player_id
                for position, count in shape.items()
                for player_id in ranked[position][:count]
            ]
            for shape in FORMATIONS
        ]
        return max(options, key=lambda ids: sum(self.points(item, gameweek) for item in ids))

    def value(self, squad: Iterable[int]) -> float:
        """Points over the horizon from the best lineup each week, with the captain doubled."""
        total = 0.0
        for gameweek in self.projections.gameweeks:
            scores = [self.points(item, gameweek) for item in self.best_eleven(squad, gameweek)]
            total += sum(scores) + max(scores)
        return total

    def plan(self, transfers: Sequence[Transfer] = ()) -> Plan:
        squad = self._after(transfers)
        starting = self.best_eleven(squad, self.next.id)

        def adjusted(player_id: int) -> float:
            return self.points(player_id, self.next.id) * self.start_chance(player_id)

        bench = sorted(
            squad - set(starting),
            key=lambda item: (self.players[item].position != "GK", -adjusted(item), item),
        )
        likely = [i for i in starting if self.start_chance(i) >= self.config.min_start_chance]
        ranked = sorted(
            likely if len(likely) >= 2 else starting,
            key=lambda item: (-self.captain_score(item), item),
        )
        first, second = ranked[:2]
        gap = self.captain_score(first) - self.captain_score(second)
        close = gap <= self.config.captain_tie + 1e-9
        if close and self._ownership([second]) < self._ownership([first]):
            first, second = second, first
        chosen = self.chosen_captain
        if chosen in likely and chosen != first:
            first, second = chosen, first
        return Plan(list(transfers), None, starting, bench, first, second)

    def captain_note(self, plan: Plan) -> str:
        """What to say about the owner's own captain pick, if he made one."""
        if self.chosen_captain is None:
            return ""
        name = self.players[self.chosen_captain].web_name
        if plan.captain == self.chosen_captain:
            return f"{name} is my own pick for GW{self.next.id}"
        return f"{name} was my pick, but he is not in the lineup or not likely to start"

    def check(self, plan: Plan) -> Verdict:
        return check_plan(self.feed, self.team, plan, self.limits, self.now, self.chips_played)

    def recommend(self, watchlist: Sequence[WatchedMove] = ()) -> Advice:
        hold = self.plan()
        verdict = self.check(hold)
        advice = Advice(
            gameweek=self.next.id,
            deadline=self.next.deadline_time,
            plan=hold,
            verdict=verdict,
            gain=None,
            reasons=[],
            risk="",
            keepers=self._keepers(),
            watch=[self._watch(move) for move in watchlist],
        )
        short = [item for item in self.owned if self.projections.short_gameweeks(item)]
        if not verdict.ok:
            advice.reasons.append("A check on the current team failed, so no transfer is suggested")
        elif short:
            weeks = self.projections.gameweeks
            advice.reasons.append(
                f"Not enough projections yet. Every player needs {self.projections.min_sources} "
                f"sources for GW{weeks[0]} to GW{weeks[-1]} before moves can be compared"
                if len(short) == len(self.owned)
                else f"{len(short)} of the "
                f"{len(self.owned)} players have fewer than {self.projections.min_sources} "
                f"projection sources for GW{weeks[0]} to GW{weeks[-1]}, so moves cannot be compared"
            )
        else:
            self._add_transfers(advice)
        advice.near_ban = self._near_ban(advice.plan)
        advice.verdict.notes += self._lineup_notes(advice.plan)
        advice.risk = self._risk(advice)
        return advice

    def _add_transfers(self, advice: Advice) -> None:
        free = self.team.free_transfers
        levels = self._search(free + 1)
        chosen: tuple[Transfer, ...] = ()
        gain = 0.0
        for count in range(1, free + 1):
            options = levels[count]
            if not options:
                continue
            needed = gain + self.config.min_gain * (count - len(chosen))
            best = options[0][0]
            close = [
                option
                for option in options
                if option[0] >= max(needed, best - self.config.transfer_tie) - 1e-9
            ]
            if close:
                gain, chosen = min(
                    close, key=lambda option: self._ownership(t.into for t in option[1])
                )

        advice.gain = gain
        if chosen:
            plan = self.plan(chosen)
            verdict = self.check(plan)
            if verdict.ok:
                advice.plan, advice.verdict = plan, verdict
                advice.waits = self.waits(chosen)
                advice.reasons.append(
                    f"Projected to gain {gain:.1f} points over "
                    f"{len(self.projections.gameweeks)} gameweeks compared with holding"
                )
            else:
                advice.gain = 0.0
                advice.reasons += ["The best move failed a check", *verdict.problems]
        else:
            covered = len(self._candidates())
            advice.reasons.append(
                f"No move gains at least {self.config.min_gain:g} points per transfer. "
                f"{covered} other players had enough projections to compare"
            )

        starters_out = sum(is_out(self.players[item]) for item in self._usual_starters())
        if levels[free + 1]:
            hit_gain, transfers = levels[free + 1][0]
            extra = hit_gain - HIT_POINTS - (advice.gain or 0.0)
            allowed = starters_out >= self.config.starters_out_for_hit and extra > 0
            if allowed or extra >= self.config.min_gain:
                plan = self.plan(transfers)
                if self.check(plan).ok:
                    advice.hit_option = (plan, hit_gain - HIT_POINTS)

    def _usual_starters(self) -> list[int]:
        """The best 11 by later gameweeks, so players out now still count as starters."""
        later = self.projections.gameweeks[-1]
        return self.best_eleven(self.owned, later)

    def _candidates(self) -> list[int]:
        return [
            player.id
            for player in self.feed.elements
            if player.id not in self.owned
            and player.can_select
            and not self.projections.short_gameweeks(player.id)
        ]

    def _search(self, most: int) -> list[list[tuple[float, tuple[Transfer, ...]]]]:
        """Best affordable plans for each number of transfers, best first."""
        by_position: dict[str, list[int]] = {}
        for player_id in self._candidates():
            by_position.setdefault(self.players[player_id].position, []).append(player_id)

        def total(player_id: int) -> float:
            return sum(self.points(player_id, week) for week in self.projections.gameweeks)

        for position, ids in by_position.items():
            best = sorted(ids, key=total, reverse=True)[:30]
            value = sorted(ids, key=lambda i: total(i) / self.players[i].now_cost, reverse=True)[
                :10
            ]
            by_position[position] = sorted({*best, *value})

        hold = self.value(self.owned)
        levels: list[list[tuple[float, tuple[Transfer, ...]]]] = [[(0.0, ())]]
        frontier: list[tuple[Transfer, ...]] = [()]
        for _ in range(most):
            found: dict[frozenset[int], tuple[float, tuple[Transfer, ...]]] = {}
            for transfers in frontier:
                squad = self._after(transfers)
                for out in sorted(squad & self.owned):
                    for into in by_position.get(self.players[out].position, []):
                        if into in squad:
                            continue
                        after = squad - {out} | {into}
                        if after not in found:
                            plan = (*transfers, Transfer(out, into))
                            found[after] = (self.value(after) - hold, plan)
            ranked = sorted(found.values(), key=lambda option: -option[0])
            legal = [option for option in ranked if self._affordable(option[1])]
            levels.append(legal)
            # Keep some unaffordable plans too: the next sale may pay for them.
            rest = [option for option in ranked if option not in legal[:BEAM]][:BEAM]
            frontier = [option[1] for option in legal[:BEAM] + rest]
        return levels

    def _affordable(self, transfers: Sequence[Transfer]) -> bool:
        clubs = Counter(self.players[item].team for item in self._after(transfers))
        return self._bank_after(transfers) >= 0 and max(clubs.values()) <= CLUB_LIMIT

    def _bank_after(self, transfers: Sequence[Transfer]) -> int:
        return self.team.bank + sum(
            self.team.selling_prices[item.out] - self.players[item.into].now_cost
            for item in transfers
        )

    def _after(self, transfers: Iterable[Transfer]) -> frozenset[int]:
        transfers = list(transfers)
        return self.owned - {item.out for item in transfers} | {item.into for item in transfers}

    def _ownership(self, ids: Iterable[int]) -> float:
        return sum(self.players[item].selected_by_percent for item in ids)

    def waits(self, transfers: Iterable[Transfer]) -> list[str]:
        """Matches still to finish before the deadline for anyone in the move."""
        lines = []
        for player_id in dict.fromkeys(i for t in transfers for i in (t.out, t.into)):
            player = self.players[player_id]
            for match in self.fixtures:
                if (
                    player.team in (match.team_h, match.team_a)
                    and match.kickoff_time
                    and match.kickoff_time < self.next.deadline_time
                    and not match.finished_provisional
                ):
                    lines.append(f"{player.web_name} against {self.opponent(player, match)}")
        return lines

    def opponent(self, player: Player, match: Fixture) -> str:
        home = match.team_h == player.team
        other = match.team_a if home else match.team_h
        short = next(team.short_name for team in self.feed.teams if team.id == other)
        return f"{short} ({'H' if home else 'A'})"

    def matches(self, player_id: int, gameweek: int) -> list[Fixture]:
        team = self.players[player_id].team
        return [
            match
            for match in self.fixtures
            if match.event == gameweek and team in (match.team_h, match.team_a)
        ]

    def _watch(self, move: WatchedMove) -> WatchResult:
        transfer = [Transfer(move.out, move.into)]
        if move.out not in self.owned or move.into in self.owned:
            return WatchResult(move, None, ["Already done, or no longer possible"], [])
        problems = []
        bank = self._bank_after(transfer)
        if bank < 0:
            problems.append(f"{format_price(-bank)} short")
        elif not self.check(self.plan(transfer)).ok:
            problems.append("Fails a rules check")
        if self.players[move.into].is_flagged:
            problems.append(self.players[move.into].flag_text)
        weeks = [self.projections.players[i][self.next.id].points for i in (move.out, move.into)]
        change = None
        if None not in weeks:
            change = self.points(move.into, self.next.id) - self.points(move.out, self.next.id)
        return WatchResult(move, change, problems, self.waits(transfer))

    def _keepers(self) -> list[int]:
        """The best five keepers next gameweek, plus any owned one, so ours get no free pass."""
        keepers = [player.id for player in self.feed.elements if player.position == "GK"]
        keepers.sort(key=lambda item: (-self.points(item, self.next.id), item))
        return [item for rank, item in enumerate(keepers) if rank < 5 or item in self.owned]

    def _lineup_notes(self, plan: Plan) -> list[str]:
        notes = []
        clubs = Counter(
            self.players[item].team
            for item in plan.starting
            if self.players[item].position in ("GK", "DEF")
        )
        for team in self.feed.teams:
            if clubs[team.id] >= 3:
                notes.append(f"{clubs[team.id]} starters rely on one {team.name} clean sheet")
        for player_id in plan.starting:
            player = self.players[player_id]
            if self.projections.players[player_id][self.next.id].points is None:
                notes.append(f"{player.web_name} has no GW{self.next.id} projection, counted as 0")
        booked = [self.players[item].web_name for item in self._near_ban(plan)]
        if booked:
            notes.append(f"One yellow card from a ban: {', '.join(booked)}")
        return notes

    def _near_ban(self, plan: Plan) -> list[int]:
        if self.next.id > BAN_LAST_GAMEWEEK:
            return []
        return [
            item
            for item in sorted(self._after(plan.transfers))
            if self.players[item].yellow_cards == BAN_YELLOWS - 1
        ]

    def _risk(self, advice: Advice) -> str:
        doubts = [
            self.players[item].web_name
            for item in advice.plan.starting
            if self.players[item].is_flagged
        ]
        if doubts:
            return f"Fitness doubts in the lineup: {', '.join(doubts)}"
        single = [
            item
            for item in advice.plan.starting
            if len(self.projections.players[item][self.next.id].by_source) < 2
        ]
        if single:
            return (
                f"{len(single)} of the 11 starters are picked on one projection source, "
                "so nothing backs it up"
            )
        for transfer in advice.plan.transfers:
            if self.projections.disagreements(transfer.into):
                name = self.players[transfer.into].web_name
                return f"The projection sources disagree about {name}"
        captain = self.players[advice.plan.captain].web_name
        return f"The captain counts double, so a quiet game from {captain} costs the most"
