import json
from datetime import UTC, datetime, timedelta

import pytest

from fpl_agent import cli, settings
from fpl_agent.inputs import InputError, load_projections
from fpl_agent.models import Bootstrap, Fixture
from fpl_agent.projections import Projection, ProjectionLimits, combine
from fpl_agent.sample import SAMPLE_NOW, SAMPLES

RAW = json.loads((SAMPLES / "bootstrap-static.json").read_text())
FEED = Bootstrap.model_validate(RAW)
FIXTURES = [
    Fixture.model_validate(row) for row in json.loads((SAMPLES / "fixtures.json").read_text())
]
LIMITS = ProjectionLimits(6, 5, 2, [["Solio", "Pras"]], 1.5)
HEADER = "source,captured_at,player,gw19,gw19_mins"
ROW = "A,2030-01-02T06:00:00-05:00,Player001,4.5,80"


def item(source="A", points=4.0, gameweek=20, minutes=None, player=1, at=SAMPLE_NOW):
    return Projection(source, at, player, gameweek, points, minutes)


def run(*typed, feed=FEED, fixtures=FIXTURES, now=SAMPLE_NOW, limits=LIMITS):
    return combine(feed, fixtures, typed, SAMPLE_NOW, limits, now)


def feed_with(player=None, events=None):
    raw = json.loads(json.dumps(RAW))
    raw["elements"][0] |= player or {}
    for event in raw["events"]:
        event |= (events or {}).get(event["id"], {})
    return Bootstrap.model_validate(raw)


def test_horizon_is_the_next_five_gameweeks():
    assert run().gameweeks == [19, 20, 21, 22, 23]


def test_sources_are_averaged():
    week = run(item("A", 4.0, minutes=90), item("B", 5.0, minutes=60)).players[1][20]
    assert (week.points, week.minutes) == (4.5, 75)


def test_linked_sources_share_one_vote():
    result = run(item("Solio", 6.0), item("pras", 8.0))
    assert result.players[1][20].by_source == {"Solio": 7.0}
    assert 20 in result.short_gameweeks(1)
    result = run(item("Solio", 6.0), item("Pras", 8.0), item("B", 3.0))
    assert result.players[1][20].points == 5.0
    assert 20 not in result.short_gameweeks(1)


def test_fpl_counts_for_the_next_gameweek_only():
    result = run(item("A", gameweek=19), item("A", gameweek=20))
    assert set(result.players[1][19].by_source) == {"FPL", "A"}
    assert set(result.players[1][20].by_source) == {"A"}
    assert result.short_gameweeks(1) == [20, 21, 22, 23]


def test_fpl_number_is_dropped_if_the_feed_still_points_at_the_old_gameweek():
    feed = feed_with(events={18: {"is_next": True}, 19: {"is_next": False}})
    result = run(feed=feed)
    assert result.sources == {}
    assert result.players[1][19].points is None
    assert "has not moved to the next gameweek" in result.notes[0]


def test_missing_numbers_are_never_guessed():
    result = run(item("A", gameweek=20), item("B", gameweek=20))
    assert result.players[1][21].points is None
    assert result.total(1) is None
    problems = result.transfer_problems({p.id: p for p in FEED.elements}, [1])
    assert problems == ["Player001 has fewer than 2 projection sources for GW19, GW21, GW22, GW23"]


def test_full_cover_gives_a_total_and_no_problems():
    typed = [item(s, 4.0, gw) for s in "AB" for gw in range(20, 24)] + [item("A", 1.0, 19)]
    result = run(*typed)
    # FPL gives this player 1.0 for GW19.
    assert result.total(1) == 17.0
    assert result.transfer_problems({p.id: p for p in FEED.elements}, [1]) == []


@pytest.mark.parametrize(
    ("at", "reason"),
    [
        (SAMPLE_NOW - timedelta(hours=6, seconds=1), "more than 6 hours old"),
        (SAMPLE_NOW + timedelta(seconds=1), "in the future"),
        (datetime(2029, 12, 28, 17, 30, tzinfo=UTC), "before the GW18 deadline"),
    ],
)
def test_stale_numbers_are_left_out_and_reported(at, reason):
    result = run(item("A", at=at), item("B"))
    assert result.players[1][20].by_source == {"B": 4.0}
    assert len(result.notes) == 1
    assert result.notes[0].startswith("A: 1 numbers left out")
    assert reason in result.notes[0]


def test_six_hours_old_is_allowed():
    result = run(item("A", at=SAMPLE_NOW - timedelta(hours=6)))
    assert result.players[1][20].by_source == {"A": 4.0}


def test_numbers_outside_the_horizon_are_reported():
    assert "outside GW19 to GW23" in run(item(gameweek=24)).notes[0]


def test_blank_gameweek_is_zero_and_needs_no_source():
    fixtures = [f for f in FIXTURES if not (f.event == 20 and 1 in (f.team_h, f.team_a))]
    result = run(item("A", 4.0), fixtures=fixtures)
    assert result.players[1][20].points == 0
    assert 20 not in result.short_gameweeks(1)
    assert "his club has no match" in result.notes[0]


def test_double_gameweek_counts_both_matches():
    extra = next(f for f in FIXTURES if f.event == 21 and 1 in (f.team_h, f.team_a))
    moved = extra.model_copy(update={"id": 999, "event": 20})
    assert run(fixtures=[*FIXTURES, moved]).players[1][20].matches == 2


@pytest.mark.parametrize(("other", "count"), [(5.4, 0), (5.5, 1), (2.5, 1)])
def test_disagreements(other, count):
    assert len(run(item("A", 4.0), item("B", other)).disagreements(1)) == count


def test_points_for_a_player_who_is_out_are_reported():
    feed = feed_with({"status": "i", "news": "Hamstring"})
    notes = run(item(gameweek=19), item(gameweek=20), feed=feed).notes
    assert len(notes) == 1
    assert "A gives Player001 4.0 in GW19, but he is injured" in notes[0]


def test_end_of_season():
    with pytest.raises(ValueError, match="no gameweeks"):
        run(now=datetime(2031, 1, 1, tzinfo=UTC))


# The CSV


def load(tmp_path, text):
    path = tmp_path / "manual_projections.csv"
    path.write_text(text, encoding="utf-8")
    return load_projections(path, FEED)


def test_csv_row(tmp_path):
    [found] = load(tmp_path, f"\ufeff{HEADER}\n{ROW}\n,,,,\n")
    assert (found.source, found.player_id, found.gameweek) == ("A", 1, 19)
    assert (found.points, found.minutes) == (4.5, 80)
    assert found.captured_at == datetime(2030, 1, 2, 11, tzinfo=UTC)


def test_empty_cells_are_missing_not_zero(tmp_path):
    assert load(tmp_path, f"{HEADER}\n{ROW.replace('4.5,80', ',')}\n") == []
    [zero] = load(tmp_path, f"{HEADER}\n{ROW.replace('4.5,80', '0,0')}\n")
    assert zero.points == 0


def test_missing_file_is_fine(tmp_path):
    assert load_projections(tmp_path / "none.csv", FEED) == []


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("source,", "origin,", "needs a column named source"),
        ("gw19,gw19_mins", "x,y", "at least one gameweek column"),
        ("gw19_mins", "gw20_mins", "unknown or repeated column"),
        ("gw19_mins", "gw19", "unknown or repeated column"),
        ("A,2030", "FPL,2030", "do not type them"),
        ("A,2030", ",2030", "source is empty"),
        ("-05:00", "", "captured_at must look like"),
        ("2030-01-02T", "1/2/2030 ", "captured_at must look like"),
        ("Player001", "Nobody", "line 2: no player"),
        ("4.5", "four", "gw19 is not a number"),
        ("4.5", "nan", "must be between"),
        ("4.5", "450", "must be between"),
        ("4.5", "", "gw19_mins is filled in but gw19 is empty"),
        (",80", ",80,9", "different number of cells"),
        (",80", "", "different number of cells"),
        (ROW, f"{ROW}\n{ROW}", "line 3: repeats"),
    ],
)
def test_csv_mistakes(tmp_path, old, new, problem):
    text = f"{HEADER}\n{ROW}\n"
    assert old in text
    with pytest.raises(InputError, match=problem):
        load(tmp_path, text.replace(old, new, 1))


# Config and command


def test_real_config():
    limits = settings.projection_limits()
    assert (limits.horizon, limits.min_sources) == (5, 2)
    assert ["Solio", "Pras"] in limits.not_independent


def test_sample_command(capsys):
    assert cli.main(["projections", "--sample"]) == 0
    output = capsys.readouterr().out
    assert "15 of 16 players have enough sources" in output
    assert "Not enough for a transfer: Player048\n" in output
    assert "Player165 GW20: Model A 2.0, Model B 4.4" in output
    assert "Model A gives Player186" in output


def test_players_with_a_gap_sort_after_a_zero_total():
    assert sorted([None, 0.0, 5.0], key=cli._best_first) == [5.0, 0.0, None]
