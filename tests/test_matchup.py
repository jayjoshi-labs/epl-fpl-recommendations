from types import SimpleNamespace

import pytest

from fpl_agent.matchup import Matchups

NEXT = 9


def match(home, away, score=None, event=1):
    return SimpleNamespace(
        event=event,
        team_h=home,
        team_a=away,
        team_h_score=score and score[0],
        team_a_score=score and score[1],
        finished=score is not None,
        finished_provisional=False,
    )


def player(position="FWD", team=1, **changes):
    numbers = {
        "position": position,
        "team": team,
        "minutes": 900,
        "status": "a",
        "chance_of_playing_next_round": None,
        "expected_goals": 5.0,
        "expected_assists": 2.0,
        "yellow_cards": 0,
        "bonus": 5,
        "saves": 30,
        "defensive_contribution": 50,
    }
    return SimpleNamespace(**(numbers | changes))


def season(*ahead):
    """Ten results each. Club 2 leaks goals, 3 is tight, and 1, 4 and 5 are ordinary."""
    results = []
    for _ in range(5):
        results += [match(2, 4, (1, 3)), match(4, 2, (4, 1))]
        results += [match(3, 5, (2, 0)), match(5, 3, (1, 1))]
        results += [match(1, 6, (2, 1)), match(6, 1, (2, 1))]
    return Matchups([*results, *ahead])


def score(who, *ahead):
    return season(*ahead).points(who, NEXT)


@pytest.mark.parametrize("position", ["MID", "FWD"])
def test_attackers_gain_against_weak_defences(position):
    weak, tight = match(1, 2, event=NEXT), match(1, 3, event=NEXT)
    assert score(player(position), weak) > score(player(position), tight) + 1


@pytest.mark.parametrize("position", ["GK", "DEF", "MID", "FWD"])
def test_home_is_better_than_away(position):
    assert score(player(position), match(1, 4, event=NEXT)) > score(
        player(position), match(4, 1, event=NEXT)
    )


def test_only_points_that_depend_on_goals_move():
    """A midfielder with no attacking numbers still earns his playing points in a hard match."""
    who = player("MID", expected_goals=0, expected_assists=0, bonus=0)
    hard, easy = score(who, match(4, 1, event=NEXT)), score(who, match(1, 3, event=NEXT))
    assert 2 <= hard < easy < 3


def test_goals_use_both_clubs_and_the_venue():
    fixture = match(1, 2, event=NEXT)
    table = season(fixture)
    scored, conceded = table.goals(fixture, 1)
    assert table.goals(fixture, 2) == (conceded, scored)
    assert scored == pytest.approx(table.home * table.attack(1) * table.defence(2))
    assert table.defence(2) > 1 > table.defence(3)


def test_minutes_double_matches_and_fitness():
    one, two = match(1, 4, event=NEXT), match(5, 1, event=NEXT)
    full = score(player(), one)
    half = player(
        minutes=450, expected_goals=2.5, expected_assists=1.0, bonus=2.5, defensive_contribution=25
    )
    assert score(half, one) == pytest.approx(full / 2)
    assert score(player(), one, two) == pytest.approx(full + score(player(), two))
    assert score(player(chance_of_playing_next_round=50), one) == pytest.approx(full / 2)
    assert score(player(status="d"), one) == pytest.approx(full / 2)
    assert score(player(status="i"), one) == 0


def test_no_number_without_enough_data():
    ahead = match(1, 4, event=NEXT)
    assert score(player(minutes=269), ahead) is None
    assert score(player()) is None  # no match
    assert score(player(), match(1, 7, event=NEXT)) is None  # a club with no results
    assert Matchups([ahead]).points(player(), NEXT) is None
