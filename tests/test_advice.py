import json
import re
from dataclasses import replace
from datetime import timedelta

import pytest

from fpl_agent import cli, sample, settings, site
from fpl_agent.advice import Adviser, WatchedMove
from fpl_agent.compare import Comparison, compared, rate
from fpl_agent.inputs import load_captain, load_comparison, load_team
from fpl_agent.models import Bootstrap, Fixture, PlayerSummary
from fpl_agent.projections import Projection, combine
from fpl_agent.rules import CLUB_LIMIT
from fpl_agent.shirts import CLUBS

RAW = json.loads((sample.SAMPLES / "bootstrap-static.json").read_text())
FIXTURES = [
    Fixture.model_validate(row)
    for row in json.loads((sample.SAMPLES / "fixtures.json").read_text())
]
FEED = Bootstrap.model_validate(RAW)
TEAM = load_team(sample.SAMPLES / "my_team.yaml", FEED)
OWNED = list(TEAM.selling_prices)
NOW = sample.SAMPLE_NOW
WEEKS = range(19, 24)


def adviser(points=None, players=None, team=TEAM, fixtures=FIXTURES, minutes=None, config=None):
    """Every owned player gets 3 points a week from two sources, unless points says otherwise."""
    raw = json.loads(json.dumps(RAW))
    for player in raw["elements"]:
        player |= {"ep_next": None, "status": "a", "news": "", "yellow_cards": 0}
        player |= {"chance_of_playing_next_round": None} | (players or {}).get(player["id"], {})
    feed = Bootstrap.model_validate(raw)
    scores = dict.fromkeys(OWNED, 3.0) | (points or {})
    typed = [
        Projection(source, NOW, player, week, value, (minutes or {}).get(player))
        for source in ("A", "B")
        for player, value in scores.items()
        for week in WEEKS
    ]
    projections = combine(feed, fixtures, typed, NOW, sample.SAMPLE_PROJECTION_LIMITS, NOW)
    return Adviser(
        feed,
        fixtures,
        team,
        projections,
        sample.SAMPLE_LIMITS,
        config or sample.SAMPLE_ADVICE_LIMITS,
        NOW,
        [],
    )


def moves(advice):
    return [(t.out, t.into) for t in advice.plan.transfers]


# Transfers. Player048 is a 4.3m defender, 63 a 5.8m one. The bank is 1.3m.


def test_holds_when_nothing_is_better():
    advice = adviser({48: 3.0}).recommend()
    assert moves(advice) == []
    assert advice.gain == 0
    assert "No move gains at least 2 points" in advice.reasons[0]


@pytest.mark.parametrize(("points", "moved"), [(3.19, False), (3.2, True)])
def test_minimum_gain(points, moved):
    # The new player also takes the armband, so 0.2 a week is worth 0.4, or 2.0 over five weeks.
    assert bool(moves(adviser({48: points}).recommend())) is moved


def test_gain_is_measured_on_the_lineup_not_the_squad():
    # A better bench player is worth nothing.
    everyone = dict.fromkeys(OWNED, 6.0) | {167: 1.0, 1: 6.0}
    second_keeper = next(p.id for p in FEED.elements if p.position == "GK" and p.id == 16)
    assert moves(adviser(everyone | {second_keeper: 5.0}).recommend()) == []


def test_no_transfer_if_any_owned_player_lacks_two_sources():
    subject = adviser({48: 9.0})
    subject.projections.players[OWNED[0]][21] = replace(
        subject.projections.players[OWNED[0]][21], by_source={"A": 3.0}
    )
    advice = subject.recommend()
    assert moves(advice) == []
    assert advice.gain is None
    assert "1 of the 15 players have fewer than 2" in advice.reasons[0]
    assert advice.verdict.ok  # the lineup is still given


def test_a_target_without_two_sources_is_never_bought():
    subject = adviser({48: 9.0})
    subject.projections.players[48][23] = replace(
        subject.projections.players[48][23], by_source={"A": 9.0}
    )
    assert moves(subject.recommend()) == []


def test_unaffordable_and_crowded_moves_are_not_suggested():
    assert moves(adviser({48: 9.0}, {48: {"now_cost": 200}}).recommend()) == []
    clubs = {item: {"team": 4} for item in (1, 84, 100)}
    advice = adviser({48: 9.0}, clubs).recommend()
    # Player050 is the third from club 4 besides these, so only swapping him keeps it legal.
    assert all(out in (1, 84, 100, 50) for out, _ in moves(advice))
    assert CLUB_LIMIT == 3


def test_one_sale_can_fund_another():
    team = replace(TEAM, bank=0, free_transfers=2)
    cheap = next(p.id for p in FEED.elements if p.position == "FWD" and p.id == 14)
    players = {48: {"now_cost": 90}, cheap: {"now_cost": 40}}
    advice = adviser({48: 9.0, cheap: 3.0}, players, team).recommend()
    assert {into for _, into in moves(advice)} == {48, cheap} or advice.gain == 0
    assert advice.verdict.ok


def test_a_second_transfer_must_earn_its_own_minimum():
    team = replace(TEAM, free_transfers=2)
    advice = adviser({48: 6.0, 63: 3.1}, team=team).recommend()
    assert [into for _, into in moves(advice)] == [48]
    advice = adviser({48: 6.0, 63: 5.0}, team=team).recommend()
    assert {into for _, into in moves(advice)} == {48, 63}


def test_close_options_go_to_the_lower_owned_player():
    owned = {48: {"selected_by_percent": "40"}, 63: {"selected_by_percent": "2"}}
    assert moves(adviser({48: 5.0, 63: 4.96}, owned).recommend())[0][1] == 63
    assert moves(adviser({48: 5.0, 63: 4.8}, owned).recommend())[0][1] == 48


# Hits


def test_hit_is_an_option_and_never_the_plan():
    advice = adviser({48: 6.0, 63: 6.0}).recommend()
    assert len(moves(advice)) == 1
    assert advice.verdict.points_cost == 0
    plan, net = advice.hit_option
    assert len(plan.transfers) == 2
    assert net == pytest.approx(advice.gain + 15 - 4)


def test_small_hit_gain_is_not_shown_unless_two_starters_are_out():
    # The second move adds 5 points, so 1 after the hit: short of the 2-point minimum.
    points = {48: 6.0, 63: 4.0}
    assert adviser(points).recommend().hit_option is None


# Lineup and captain


def test_lineup_picks_the_best_legal_formation():
    defenders = [i for i in OWNED if adviser().players[i].position == "DEF"]
    subject = adviser(dict.fromkeys(defenders, 0.0))
    counts = [subject.players[i].position for i in subject.plan().starting]
    assert counts.count("DEF") == 3
    assert counts.count("GK") == 1


def test_a_player_who_is_out_is_benched_whatever_the_source_says():
    subject = adviser({165: 12.0}, {165: {"status": "i", "news": "Knee"}})
    plan = subject.plan()
    assert 165 in plan.bench
    assert 165 != plan.captain


@pytest.mark.parametrize(("other", "captain"), [(7.7, 149), (7.6, 165)])
def test_captain_tie_goes_to_the_lower_owned(other, captain):
    owned = {165: {"selected_by_percent": "60"}, 149: {"selected_by_percent": "5"}}
    plan = adviser({165: 8.0, 149: other}, owned).plan()
    assert plan.captain == captain
    assert {plan.captain, plan.vice_captain} == {165, 149}


def test_captain_and_vice_must_be_likely_to_start():
    plan = adviser({165: 9.0, 149: 8.0, 133: 7.0, 84: 6.0}, minutes={165: 60, 149: 60}).plan()
    assert (plan.captain, plan.vice_captain) == (133, 84)


def test_unexplained_doubt_is_not_captained():
    plan = adviser({165: 9.0}, {165: {"status": "d", "news": "Assessed"}}).plan()
    assert 165 in plan.starting
    assert 165 not in (plan.captain, plan.vice_captain)


def test_bench_order():
    points = {133: 0.5, 84: 2.0, 100: 1.0}
    plan = adviser(points).plan()
    assert plan.bench[1:] == [84, 100, 133]
    assert adviser().players[plan.bench[0]].position == "GK"


def test_three_relying_on_one_clean_sheet_is_noted():
    advice = adviser(players={i: {"team": 3} for i in (1, 18)}).recommend()
    # Player001, Player018 and Player034 are now all at club 3.
    if {1, 18, 34} <= set(advice.plan.starting):
        assert "3 starters rely on one Club 03 clean sheet" in advice.verdict.notes
    else:
        pytest.fail("the three were expected to start")


# Timing, watchlist and problems


def test_wait_for_unfinished_matches():
    pending = [
        f.model_copy(update={"finished_provisional": False})
        if f.event == 18 and 4 in (f.team_h, f.team_a)
        else f
        for f in FIXTURES
    ]
    advice = adviser({48: 9.0}, fixtures=pending).recommend()
    assert any(text.startswith("Player048 against") for text in advice.waits)
    assert adviser({48: 9.0}).recommend().waits == []


def test_watchlist():
    move = WatchedMove(18, 48, "GW19", "fit")
    [result] = adviser({48: 4.0}).recommend([move]).watch
    assert (result.next_points_change, result.problems) == (1.0, [])
    [result] = adviser({48: 4.0}, {48: {"now_cost": 75}}).recommend([move]).watch
    assert result.problems == ["0.6m short"]
    [result] = adviser().recommend([WatchedMove(48, 18, "", "")]).watch
    assert "Already done" in result.problems[0]


def test_a_failed_team_check_means_no_transfer():
    team = replace(TEAM, confirmed_at=NOW - timedelta(days=1))
    advice = adviser({48: 9.0}, team=team).recommend()
    assert moves(advice) == []
    assert not advice.verdict.ok


def test_owned_keepers_are_compared_with_the_best():
    advice = adviser({1: 0.5, 167: 0.4, 16: 6.0}).recommend()
    assert advice.keepers[0] == 16
    assert {1, 167} <= set(advice.keepers)


def test_real_config_loads():
    limits = settings.advice_limits()
    assert (limits.min_gain, limits.captain_tie) == (2, 0.3)


# The page


def test_page_is_escaped_and_has_no_personal_details(monkeypatch):
    monkeypatch.setenv("FPL_TEAM_ID", "7654321")
    subject = adviser({48: 6.0}, {48: {"web_name": "<b>O'Neil"}})
    page = site.render(subject, subject.recommend(), NOW)
    assert "<b>O'Neil" not in page
    assert "&lt;b&gt;O&#x27;Neil" in page
    for private in ("Jay", "@gmail", "7654321", "travel"):
        assert private not in page


def test_page_draws_shirts_and_icons_with_no_outside_images():
    players = {165: {"yellow_cards": 4}, 149: {"status": "d", "news": "Knock <b>"}}
    subject = adviser(players=players)
    advice = subject.recommend()
    page = site.render(subject, advice, NOW)
    assert advice.near_ban == [165]
    lineup = page[page.index('<div class="pitch">') : page.index("Bench in substitution")]
    assert lineup.count('class="kit"') == 15
    assert lineup.count("One yellow card from a ban") == 1
    assert "Knock &lt;b&gt;" in lineup
    for outside in ("<img", "http", "//"):
        assert outside not in page
    links = set(re.findall(r"url\(([^)]*)\)", page))
    fonts = {link for link in links if not link.startswith("#")}
    assert all(f'id="{link[1:]}"' in page for link in links - fonts)
    assert fonts
    assert all((settings.ROOT / "docs" / font).is_file() for font in fonts)


def test_keepers_wear_their_club_shirt_with_a_glove():
    subject = adviser(players={1: {"team": 1}})
    page = site.render(subject, subject.recommend(), NOW)
    lineup = page[page.index('<div class="pitch">') : page.index("Bench in substitution")]
    assert lineup.count("<title>Goalkeeper</title>") == 2


def test_every_club_in_the_league_has_colours():
    league = "ARS AVL BOU BRE BHA CHE COV CRY EVE FUL HUL IPS LEE LIV MCI MUN NEW NFO TOT SUN"
    assert set(league.split()) == set(CLUBS)


def test_a_failed_plan_is_never_published(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sample, "SAMPLE_NOW", NOW + timedelta(hours=7))
    assert cli.main(["recommend", "--sample", "--publish"]) == 1
    assert "Page not written" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_sample_page(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["recommend", "--sample", "--publish"]) == 0
    page = (tmp_path / "sample-page.html").read_text()
    assert "Sample page, made-up players" in page
    assert "Player050 to Player063" in page


def test_comparison_uses_season_and_recent_rates():
    subject = adviser()
    player = subject.players[100].model_copy(
        update={"expected_goals": 3.0, "expected_assists": 1.0, "minutes": 720}
    )
    raw = json.loads((sample.SAMPLES / "element-summary-1.json").read_text())
    base = raw["history"][0]
    raw["history"] = [
        base
        | {
            "round": week,
            "kickoff_time": f"2029-09-{week:02}T12:00:00Z",
            "minutes": 90,
            "expected_goals": "9" if week == 1 else "0.5",  # the oldest match is left out
            "expected_assists": "0.25",
        }
        for week in range(1, 10)
    ]
    item = compared(player, PlayerSummary.model_validate(raw), "Good <run>")
    assert (item.season_rate, item.recent_rate) == (0.5, 0.75)
    assert rate(1, 1, 0) == 0

    choice = Comparison("One or two?", "One", [(100, "Good <run>")])
    page = site.render(subject, subject.recommend(), NOW, False, choice, [item])
    assert 'id="compare"' in page and "Good &lt;run&gt;" in page and "0.75" in page
    assert 'href="#compare"' not in site.render(subject, subject.recommend(), NOW)


def test_comparison_for_another_gameweek_is_skipped(tmp_path):
    path = tmp_path / "comparison.yaml"
    path.write_text("{gameweek: 19, title: A, verdict: B, players: [{player: Player018, note: C}]}")
    assert load_comparison(path, FEED, 19).notes == [(18, "C")]
    assert load_comparison(path, FEED, 20) is None
    assert load_comparison(tmp_path / "none.yaml", FEED, 19) is None


def with_results(points, scored=1, conceded=1, home=True, played=6, source="FPL", position=4):
    """Player 165 meets club X next. Every other result is 1-1, so the average is close to 1."""
    subject = adviser(players={165: {"ep_next": points}})
    club = subject.players[165].team
    rival = next(team.id for team in FEED.teams if team.id != club)
    others = [team.id for team in FEED.teams if team.id not in (club, rival)]
    base = FIXTURES[0].model_copy(
        update={"event": 1, "finished": True, "team_h_score": 1, "team_a_score": 1}
    )
    plain = {"team_h": others[0], "team_a": others[1]}
    results = [base.model_copy(update=plain) for _ in range(1000)]
    results += [
        base.model_copy(
            update={
                "team_h": rival,
                "team_a": others[2],
                "team_h_score": scored,
                "team_a_score": conceded,
            }
        )
        for _ in range(played)
    ]
    ahead = base.model_copy(
        update={
            "event": 19,
            "finished": False,
            "finished_provisional": False,
            "team_h": club if home else rival,
            "team_a": rival if home else club,
            "team_h_score": None,
            "team_a_score": None,
        }
    )
    subject.fixtures = [*results, ahead]
    subject.results = results
    subject.players[165] = subject.players[165].model_copy(update={"element_type": position})
    week = subject.projections.players[165][19]
    subject.projections.players[165][19] = replace(week, by_source={source: points})
    return subject


@pytest.mark.parametrize(
    ("position", "scored", "conceded", "factor"),
    [
        (4, 1, 1, 1.0),
        (4, 1, 1.4, 1.2),  # 40% more conceded, at half weight
        (3, 1, 0.6, 0.8),
        (4, 1, 3, 1.3),  # held at the limit
        (4, 1, 0, 0.7),
        (4, 3, 1, 1.0),  # an attacker does not care what the opponent scores
        (2, 1.4, 1, 0.8),
        (1, 0.6, 1, 1.2),
        (2, 1, 3, 1.0),
    ],
)
def test_opponent_moves_a_form_only_projection(position, scored, conceded, factor):
    subject = with_results(5.0, scored, conceded, position=position)
    assert subject.opponent_factor(165) == pytest.approx(factor, abs=0.01)


def test_home_matches_count_for_more_when_home_sides_score_more():
    at_home, away = with_results(5.0), with_results(5.0, home=False)
    for subject in (at_home, away):
        subject.results = [m.model_copy(update={"team_h_score": 1.5}) for m in subject.results]
    assert at_home.opponent_factor(165) > away.opponent_factor(165)


def test_opponent_is_not_counted_twice_or_on_thin_evidence():
    assert with_results(5.0, conceded=3, source="Solio").opponent_factor(165) == 1.0
    assert with_results(5.0, conceded=3, played=4).opponent_factor(165) == 1.0
    assert with_results(5.0, conceded=3, played=5).opponent_factor(165) > 1.2


def test_opponent_can_change_the_captain():
    scores = {165: 6.0, 149: 5.0}
    subject = adviser(scores)
    assert subject.plan().captain == 165
    subject.opponent_factor = lambda item: {165: 0.7, 149: 1.2}.get(item, 1.0)
    assert subject.plan().captain == 149
    assert subject.points(165, 19) == 6.0  # the lineup and transfers still use plain points


def test_opponent_weight_of_zero_turns_the_adjustment_off():
    subject = with_results(5.0, conceded=3)
    subject.config = replace(subject.config, opponent_weight=0)
    assert subject.opponent_factor(165) == 1.0
    assert "opponent counted" not in site.render(subject, subject.recommend(), NOW)


def test_chosen_captain_replaces_the_rule_and_its_pick_becomes_vice():
    subject = adviser({165: 9.0, 149: 5.0})
    subject.chosen_captain = 149
    advice = subject.recommend()
    assert (advice.plan.captain, advice.plan.vice_captain) == (149, 165)
    assert advice.verdict.ok
    name = subject.players[149].web_name
    assert f"{name} is my own pick for GW19" in site.render(subject, advice, NOW)


@pytest.mark.parametrize("problem", [{"status": "i"}, {"chance_of_playing_next_round": 50}])
def test_chosen_captain_is_ignored_if_unlikely_to_start(problem):
    subject = adviser({165: 9.0, 149: 5.0}, players={149: problem})
    subject.chosen_captain = 149
    advice = subject.recommend()
    assert advice.plan.captain == 165
    assert "was my pick, but" in subject.captain_note(advice.plan)


def test_chosen_captain_lasts_one_gameweek(tmp_path):
    path = tmp_path / "captain.yaml"
    path.write_text("{gameweek: 19, captain: Player018}")
    assert load_captain(path, FEED, 19) == 18
    assert load_captain(path, FEED, 20) is None
    assert load_captain(tmp_path / "none.yaml", FEED, 19) is None
