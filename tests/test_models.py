import json
from datetime import timedelta

import pytest

from fpl_agent.models import Bootstrap, Player, format_price
from fpl_agent.sample import SAMPLES

FEED = json.loads((SAMPLES / "bootstrap-static.json").read_text())


def player(**changes):
    return Player.model_validate(FEED["elements"][0] | changes)


def test_text_numbers_become_numbers():
    parsed = player(form="6.2", ep_next="4.5", expected_goals="3.10")
    assert (parsed.form, parsed.ep_next, parsed.expected_goals) == (6.2, 4.5, 3.1)


@pytest.mark.parametrize(
    ("tenths", "text"), [(68, "6.8m"), (40, "4.0m"), (145, "14.5m"), (3, "0.3m")]
)
def test_prices_are_in_tenths(tenths, text):
    assert format_price(tenths) == text


@pytest.mark.parametrize(
    ("changes", "flagged"),
    [
        ({}, False),
        ({"chance_of_playing_next_round": 100}, False),
        ({"status": "d"}, True),
        ({"status": "i"}, True),
        ({"news": "Late fitness test"}, True),
        ({"chance_of_playing_next_round": 75}, True),
        ({"chance_of_playing_next_round": 0}, True),
    ],
)
def test_flags_use_status_chance_and_news(changes, flagged):
    assert player(**changes).is_flagged is flagged


def test_missing_chance_is_reported_not_guessed():
    text = player(status="d", news="Being assessed").flag_text
    assert text == "doubtful, chance not given: Being assessed"


def test_gameweek_changes_over_exactly_at_the_deadline():
    feed = Bootstrap.model_validate(FEED)
    deadline = next(event.deadline_time for event in feed.events if event.id == 19)
    before = deadline - timedelta(seconds=1)
    assert feed.upcoming_gameweeks(before)[0].id == 19
    assert feed.last_locked_gameweek(before).id == 18
    assert feed.upcoming_gameweeks(deadline)[0].id == 20
    assert feed.last_locked_gameweek(deadline).id == 19


def test_no_gameweek_is_locked_before_the_season():
    feed = Bootstrap.model_validate(FEED)
    first = min(event.deadline_time for event in feed.events)
    assert feed.last_locked_gameweek(first - timedelta(days=1)) is None
