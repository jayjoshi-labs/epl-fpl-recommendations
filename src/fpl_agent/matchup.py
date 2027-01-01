"""Expected points for the next gameweek from each player's own numbers and the match itself.

FPL's ep_next is recent form and ignores the opponent, so this replaces it when there is enough
data. Goals in a match depend on four things: whether the club is at home, how well it scores, how
badly the opponent defends, and the league average. Only the points that depend on goals move with
the match. Points for playing, tackling and so on do not.
"""

from collections.abc import Sequence
from math import exp, factorial

from .models import Fixture, Player

MIN_RESULTS = 5  # a club needs this many results
MIN_MINUTES = 270  # and a player this many minutes
AVERAGE_WEIGHT = 6  # each club's record is mixed with this many average matches, to calm luck
GOAL = {"GK": 10, "DEF": 6, "MID": 5, "FWD": 4}
CLEAN_SHEET = {"GK": 4, "DEF": 4, "MID": 1, "FWD": 0}
DEFENSIVE_TARGET = {"DEF": 10, "MID": 12, "FWD": 12}


def _chance(average: float, count: int) -> float:
    """The chance of exactly this many, when this many are average."""
    return exp(-average) * average**count / factorial(count)


class Matchups:
    def __init__(self, fixtures: Sequence[Fixture]):
        played = [
            match
            for match in fixtures
            if (match.finished or match.finished_provisional)
            and match.team_h_score is not None
            and match.team_a_score is not None
        ]
        self.fixtures = fixtures
        self.home = sum(match.team_h_score for match in played) / max(1, len(played))
        self.away = sum(match.team_a_score for match in played) / max(1, len(played))
        # Each result is compared with the average for its venue, so home and away are both fair.
        self.scored: dict[int, list[float]] = {}
        self.conceded: dict[int, list[float]] = {}
        if not self.home or not self.away:
            return
        for match in played:
            at_home, away = match.team_h_score / self.home, match.team_a_score / self.away
            self.scored.setdefault(match.team_h, []).append(at_home)
            self.conceded.setdefault(match.team_a, []).append(at_home)
            self.scored.setdefault(match.team_a, []).append(away)
            self.conceded.setdefault(match.team_h, []).append(away)

    def known(self, team: int) -> bool:
        return len(self.scored.get(team, ())) >= MIN_RESULTS

    def attack(self, team: int) -> float:
        return self._strength(self.scored[team])

    def defence(self, team: int) -> float:
        """Above 1 concedes more than average."""
        return self._strength(self.conceded[team])

    @staticmethod
    def _strength(results: list[float]) -> float:
        return (sum(results) + AVERAGE_WEIGHT) / (len(results) + AVERAGE_WEIGHT)

    def goals(self, match: Fixture, team: int) -> tuple[float, float]:
        """Goals this club should score and concede in the match."""
        at_home = match.team_h == team
        rival = match.team_a if at_home else match.team_h
        ours, theirs = (self.home, self.away) if at_home else (self.away, self.home)
        return (
            ours * self.attack(team) * self.defence(rival),
            theirs * self.attack(rival) * self.defence(team),
        )

    def points(self, player: Player, gameweek: int) -> float | None:
        """Expected points, or None if there is too little to go on."""
        matches = [
            match
            for match in self.fixtures
            if match.event == gameweek and player.team in (match.team_h, match.team_a)
        ]
        clubs = {club for match in matches for club in (match.team_h, match.team_a)}
        if not matches or player.minutes < MIN_MINUTES or not all(map(self.known, clubs)):
            return None
        chance = player.chance_of_playing_next_round
        if chance is None:
            chance = {"a": 100, "d": 50}.get(player.status, 0)
        return sum(self._match_points(player, match) for match in matches) * chance / 100

    def _match_points(self, player: Player, match: Fixture) -> float:
        position = player.position
        scored, conceded = self.goals(match, player.team)
        average = (self.home + self.away) / 2
        # How this match compares with the club's usual one
        boost = scored / (average * self.attack(player.team))
        nineties = player.minutes / 90
        share = min(1.0, nineties / len(self.scored[player.team]))  # of a match he usually plays

        points = 2.0 - player.yellow_cards / nineties
        points += boost * player.expected_goals / nineties * GOAL[position]
        points += boost * player.expected_assists / nineties * 3
        points += player.bonus / nineties * (boost if position in ("MID", "FWD") else 1)
        points += CLEAN_SHEET[position] * exp(-conceded)
        if position in ("GK", "DEF"):
            points -= sum(_chance(conceded, goals) * (goals // 2) for goals in range(2, 9))
        if position == "GK":
            points += player.saves / nineties / 3 * conceded / average
        else:
            usual = player.defensive_contribution / nineties
            target = DEFENSIVE_TARGET[position]
            points += 2 * (1 - sum(_chance(usual, count) for count in range(target)))
        return points * share
