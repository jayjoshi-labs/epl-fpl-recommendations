import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from fpl_agent import settings
from fpl_agent.inputs import load_plan, load_team
from fpl_agent.models import Bootstrap, ChipPlay
from fpl_agent.rules import (
    Transfer,
    check_plan,
    chip_problems,
    selling_price,
    simplify_name,
    transfer_cost,
)
from fpl_agent.sample import SAMPLE_LIMITS, SAMPLE_NOW, SAMPLES

RAW = json.loads((SAMPLES / "bootstrap-static.json").read_text())
FEED = Bootstrap.model_validate(RAW)
TEAM = load_team(SAMPLES / "my_team.yaml", FEED)
PLAN = load_plan(SAMPLES / "plan.yaml", FEED)  # Player018 out, Player048 in
HOLD = replace(
    PLAN, transfers=[], starting=[18 if player == 48 else player for player in PLAN.starting]
)


def feed_with(player_changes=None, **changes):
    raw = json.loads(json.dumps(RAW)) | changes
    for player in raw["elements"]:
        player |= (player_changes or {}).get(player["id"], {})
    return Bootstrap.model_validate(raw)


def check(team=TEAM, plan=PLAN, feed=FEED, limits=SAMPLE_LIMITS, now=SAMPLE_NOW, chips=()):
    return check_plan(feed, team, plan, limits, now, chips)


def swap(plan, old, new):
    def change(ids):
        return [new if player == old else player for player in ids]

    return replace(plan, starting=change(plan.starting), bench=change(plan.bench))


def test_a_legal_plan_and_a_hold_both_pass():
    assert check().problems == []
    assert check(plan=HOLD).problems == []


# Selling prices and budget


@pytest.mark.parametrize(
    ("bought_at", "now_cost", "expected"),
    [
        (60, 60, 60),
        (60, 61, 60),  # half of 0.1m rounds down to nothing
        (60, 62, 61),
        (60, 63, 61),
        (60, 67, 63),
        (60, 59, 59),  # a fall is taken in full
        (60, 55, 55),
    ],
)
def test_selling_price(bought_at, now_cost, expected):
    assert selling_price(bought_at, now_cost) == expected


def test_budget_uses_the_selling_price_not_the_current_price():
    # Player018 costs 5.8m now but was bought at 5.5m, so sells for 5.6m.
    assert TEAM.selling_prices[18] == 56
    feed = feed_with({48: {"now_cost": 69}})
    assert check(feed=feed).bank_after == 0
    assert check(feed=feed).problems == []
    dearer = check(feed=feed_with({48: {"now_cost": 70}}))
    assert dearer.problems == ["over budget by 0.1m"]


def test_selling_price_above_the_current_price_is_rejected():
    team = replace(TEAM, selling_prices=TEAM.selling_prices | {34: 75})
    assert check(team).problems == ["Player034 cannot sell for 7.5m when the price is 7.4m"]


# Squad


def test_squad_shape():
    # Selling a defender for a midfielder.
    plan = swap(replace(PLAN, transfers=[Transfer(18, 53)]), 48, 53)
    problems = check(plan=plan).problems
    assert "squad has 4 DEF, needs 5" in problems
    assert "squad has 6 MID, needs 5" in problems


def test_three_from_a_club_is_allowed_and_four_is_not():
    # Player048 is at club 4, where the squad already has Player050.
    three = feed_with({34: {"team": 4}})
    assert check(feed=three).problems == []
    four = feed_with({34: {"team": 4}, 84: {"team": 4}})
    assert check(feed=four).problems == ["squad has 4 players from Club 04, limit 3"]


def test_holding_is_allowed_when_a_real_move_breaks_the_club_limit():
    feed = feed_with({player: {"team": 4} for player in (34, 84, 100)})
    verdict = check(plan=HOLD, feed=feed)
    assert verdict.ok
    assert verdict.notes == ["squad has 4 players from Club 04, limit 3"]


# Transfers


@pytest.mark.parametrize(
    ("transfers", "problem"),
    [
        ([Transfer(19, 48)], "Player019 is not in the squad to sell"),
        ([Transfer(18, 34)], "Player034 is already in the squad"),
        ([Transfer(18, 48), Transfer(18, 49)], "Player018 is sold twice"),
        ([Transfer(18, 48), Transfer(34, 48)], "Player048 is bought twice"),
    ],
)
def test_impossible_transfers(transfers, problem):
    assert problem in check(plan=replace(PLAN, transfers=transfers)).problems


def test_a_player_who_left_the_league_cannot_be_bought():
    problems = check(feed=feed_with({48: {"can_select": False}})).problems
    assert problems == ["Player048 cannot be bought in FPL"]


@pytest.mark.parametrize(
    ("count", "free", "chip", "expected"),
    [
        (0, 1, None, (0, 0)),
        (1, 1, None, (1, 0)),
        (2, 1, None, (1, 4)),
        (3, 1, None, (1, 8)),
        (1, 0, None, (0, 4)),
        (5, 5, None, (5, 0)),
        (2, 1, "bboost", (1, 4)),
        (2, 1, "3xc", (1, 4)),
        (9, 1, "wildcard", (0, 0)),
        (9, 1, "freehit", (0, 0)),
    ],
)
def test_transfer_cost(count, free, chip, expected):
    assert transfer_cost(count, free, chip) == expected


@pytest.mark.parametrize(("free", "next_free"), [(1, 2), (4, 5), (5, 5)])
def test_unused_transfers_roll_over_up_to_five(free, next_free):
    verdict = check(replace(TEAM, free_transfers=free), HOLD)
    assert verdict.next_free_transfers == next_free


@pytest.mark.parametrize("free", [-1, 6])
def test_impossible_free_transfer_counts(free):
    assert "free transfers is not between" in check(replace(TEAM, free_transfers=free)).problems[0]


# Lineup


@pytest.mark.parametrize(
    ("start", "bench", "problem"),
    [
        (167, 133, "lineup has 2 GK, needs exactly 1"),
        (68, 48, "lineup has 2 DEF, needs 3 to 5"),
    ],
)
def test_formation(start, bench, problem):
    starting = [start if player == bench else player for player in PLAN.starting]
    subs = [bench if player == start else player for player in PLAN.bench]
    assert check(plan=replace(PLAN, starting=starting, bench=subs)).problems == [problem]


@pytest.mark.parametrize(
    ("starting", "problem"),
    [
        # 5 DEF, 5 MID, 0 FWD
        ([1, 48, 34, 50, 186, 202, 68, 84, 100, 116, 222], "lineup has 0 FWD, needs 1 to 3"),
        # 5 DEF, 1 MID, 3 FWD is only 10 players, so the second keeper makes 11
        ([1, 167, 48, 34, 50, 186, 202, 68, 133, 149, 165], "lineup has 1 MID, needs 2 to 5"),
        ([48, 34, 50, 186, 68, 84, 100, 116, 133, 149, 165], "lineup has 0 GK, needs exactly 1"),
    ],
)
def test_minimum_in_each_position(starting, problem):
    everyone = {*PLAN.starting, *PLAN.bench}
    plan = replace(
        PLAN,
        starting=starting,
        bench=sorted(everyone - set(starting)),
        captain=starting[2],
        vice_captain=starting[3],
    )
    assert problem in check(plan=plan).problems


def test_lineup_must_use_the_squad_after_transfers():
    problems = check(plan=swap(PLAN, 48, 18)).problems
    assert "Player018 is in the lineup or bench but not owned" in problems
    assert "Player048 is missing from the lineup and bench" in problems


def test_lineup_size_and_repeats():
    plan = replace(PLAN, starting=[*PLAN.starting, 165])
    problems = check(plan=plan).problems
    assert "lineup has 12 starters, needs 11" in problems
    assert "Player165 is in the lineup or bench twice" in problems


def test_captain_and_vice():
    benched = check(plan=replace(PLAN, captain=68)).problems
    assert benched == ["captain Player068 is not in the starting 11"]
    benched = check(plan=replace(PLAN, vice_captain=68)).problems
    assert benched == ["vice-captain Player068 is not in the starting 11"]
    same = check(plan=replace(PLAN, vice_captain=PLAN.captain)).problems
    assert same == ["captain and vice-captain are the same player"]


# Confirming the team


@pytest.mark.parametrize(
    ("confirmed_at", "problem"),
    [
        (datetime(2029, 12, 28, 17, 30, tzinfo=UTC), "not confirmed since the GW18 deadline"),
        (SAMPLE_NOW - timedelta(hours=6, seconds=1), "more than 6 hours ago"),
        (SAMPLE_NOW + timedelta(seconds=1), "in the future"),
    ],
)
def test_unconfirmed_team(confirmed_at, problem):
    problems = check(replace(TEAM, confirmed_at=confirmed_at)).problems
    assert len(problems) == 1
    assert problem in problems[0]


def test_team_confirmed_exactly_six_hours_ago_is_allowed():
    assert check(replace(TEAM, confirmed_at=SAMPLE_NOW - timedelta(hours=6))).ok


def test_team_for_the_wrong_gameweek():
    assert check(replace(TEAM, gameweek=18)).problems == ["team is for GW18, but GW19 is next"]


# Chips


def test_chip_windows_and_uses():
    first_half = [ChipPlay(name="wildcard", event=4)]
    assert chip_problems(FEED, "wildcard", 19, first_half) == [
        "Wildcard is already used for GW1 to GW19"
    ]
    assert chip_problems(FEED, "wildcard", 20, first_half) == []
    assert chip_problems(FEED, "wildcard", 39, []) == ["Wildcard cannot be played in GW39"]


def test_one_chip_per_gameweek():
    played = [ChipPlay(name="bboost", event=20)]
    assert "only one chip" in chip_problems(FEED, "3xc", 20, played)[0]


def test_chip_needs_the_history_to_be_known():
    assert (
        "without the FPL team ID"
        in check(plan=replace(PLAN, chip="bboost"), chips=None).problems[0]
    )
    assert check(chips=None).ok


# Flags


def test_a_normal_move_has_no_flags():
    assert check().flags == []


def test_points_hit_is_flagged():
    verdict = check(replace(TEAM, free_transfers=0))
    assert verdict.ok
    assert verdict.points_cost == 4
    assert verdict.flags == ["Points hit: -4. Show the no-hit option too"]


def test_chip_is_flagged():
    verdict = check(plan=replace(PLAN, chip="wildcard"))
    assert verdict.ok
    assert verdict.flags == ["Chip: Wildcard"]
    assert verdict.next_free_transfers is None


@pytest.mark.parametrize("name", ["Haaland", "B.Fernandes"])
def test_selling_a_key_player_is_flagged_using_the_real_config(name):
    feed = feed_with({18: {"web_name": name}})
    assert check(feed=feed, limits=settings.limits()).flags == [f"Selling {name}"]


def test_unknown_flag_rule_is_an_error_not_ignored():
    with pytest.raises(ValueError, match="unknown rule"):
        check(limits=replace(SAMPLE_LIMITS, always_flag=("points hits",)))


def test_a_flagged_name_that_matches_nobody_is_reported():
    verdict = check(limits=replace(SAMPLE_LIMITS, always_flag=("selling Halaand",)))
    assert verdict.notes == ["config.yaml flags 'selling Halaand', but no player has that name"]


def test_injury_doubts_on_new_or_captained_players_are_flagged():
    doubt = {"status": "d", "news": "Knock"}
    flags = check(feed=feed_with({48: doubt, 165: doubt, 149: doubt})).flags
    assert [flag.split(",")[0] for flag in flags] == [
        "Buying Player048",
        "Captain Player165 is doubtful",
        "Vice-captain Player149 is doubtful",
    ]


# FPL changing its own rules


@pytest.mark.parametrize(
    ("setting", "value", "label"),
    [
        ("squad_team_limit", 4, "players per club"),
        ("transfers_sell_on_fee", 0.4, "sell-on share"),
        ("max_extra_free_transfers", 5, "saved free transfers"),
        ("element_sell_at_purchase_price", True, "selling at purchase price"),
    ],
)
def test_a_rule_change_by_fpl_stops_the_advice(setting, value, label):
    feed = feed_with(game_settings=RAW["game_settings"] | {setting: value})
    problems = check(feed=feed).problems
    assert len(problems) == 1
    assert label in problems[0]


def test_a_formation_change_by_fpl_stops_the_advice():
    kinds = [
        kind | ({"squad_min_play": 2} if kind["id"] == 2 else {}) for kind in RAW["element_types"]
    ]
    assert "fewest DEF in a lineup" in check(feed=feed_with(element_types=kinds)).problems[0]


@pytest.mark.parametrize(
    ("typed", "official"),
    [("Odegaard", "Ødegaard"), ("Gross", "Groß"), ("muharemovic", "Muharemović"), ("A  B", "a b")],
)
def test_names_match_without_accents(typed, official):
    assert simplify_name(typed) == simplify_name(official)
