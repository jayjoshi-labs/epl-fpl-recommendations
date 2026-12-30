import json

import pytest

from fpl_agent.inputs import InputError, find_player, load_plan, load_team
from fpl_agent.models import Bootstrap
from fpl_agent.sample import SAMPLES

RAW = json.loads((SAMPLES / "bootstrap-static.json").read_text())
RAW["elements"][0]["web_name"] = "Ødegaard"
RAW["elements"][1]["web_name"] = "Palmer"
RAW["elements"][15]["web_name"] = "Palmer"  # a different club
RAW["teams"][1]["name"] = "Ipswich Town"
FEED = Bootstrap.model_validate(RAW)
SAMPLE_FEED = Bootstrap.model_validate_json((SAMPLES / "bootstrap-static.json").read_text())


@pytest.mark.parametrize(
    ("name", "player_id"),
    [
        ("Odegaard", 1),
        ("Palmer (Ipswich Town)", 16),
        ("Palmer (Ipswich)", 16),
        ("Palmer (c01)", 2),
        (16, 16),
        ("sample player003", 3),
    ],
)
def test_find_player(name, player_id):
    assert find_player(FEED, name).id == player_id


def test_shared_names_are_not_guessed():
    with pytest.raises(InputError, match=r"more than one player: Palmer \(C01, id 2\), Palmer"):
        find_player(FEED, "Palmer")


@pytest.mark.parametrize("name", ["Nobody", 9999, "Palmer (C09)", "Palmer (Ips)", "Palmer ()", ""])
def test_unknown_names(name):
    with pytest.raises(InputError, match="no player"):
        find_player(FEED, name)


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("bank: 1.3", "bank: 1.35", "0.1m steps"),
        ("bank: 1.3", "bank: -0.1", "bank"),
        ("bank: 1.3", "", "bank"),
        ("bank: 1.3", "bank: 1.3\nbnak: 1", "bnak"),
        ("T06:30:00-05:00", "T06:30:00", "confirmed_at"),
        ("  - {player: Player001, selling_price: 4.1}\n", "", "squad"),
        ("Player167", "Player001", "Player001 is listed twice"),
        ("bought_at: 5.5", "bought_at: 5.5, selling_price: 5.6", "either selling_price"),
        ("player: Player018, bought_at: 5.5", "player: Player018", "either selling_price"),
        ("squad:", "squad: [", "not valid YAML"),
    ],
)
def test_mistakes_in_the_team_file(tmp_path, old, new, problem):
    text = (SAMPLES / "my_team.yaml").read_text()
    assert old in text
    path = tmp_path / "my_team.yaml"
    path.write_text(text.replace(old, new, 1))
    with pytest.raises(InputError, match=problem):
        load_team(path, SAMPLE_FEED)


def test_money_is_exact(tmp_path):
    text = (SAMPLES / "my_team.yaml").read_text()
    path = tmp_path / "my_team.yaml"
    for tenths in range(0, 200):
        path.write_text(text.replace("bank: 1.3", f"bank: {tenths // 10}.{tenths % 10}"))
        assert load_team(path, SAMPLE_FEED).bank == tenths


def test_only_one_chip_can_be_named(tmp_path):
    text = (SAMPLES / "plan.yaml").read_text()
    path = tmp_path / "plan.yaml"
    path.write_text(text.replace("chip: null", "chip: [bboost, 3xc]"))
    with pytest.raises(InputError, match="chip"):
        load_plan(path, SAMPLE_FEED)


def test_missing_file_says_what_to_copy(tmp_path):
    with pytest.raises(InputError, match="Copy samples/my_team.yaml"):
        load_team(tmp_path / "my_team.yaml", SAMPLE_FEED)
