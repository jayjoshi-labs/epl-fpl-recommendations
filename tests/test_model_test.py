import json
from types import SimpleNamespace

import pytest

from fpl_agent import cli, model_test, sample
from fpl_agent.matchup import Matchups


def entry(form, match):
    return {
        "saved_at": "x",
        "picks": {
            "form": {"captain": form[0], "top": form},
            "match": {"captain": match[0], "top": match},
        },
    }


FEED = SimpleNamespace(elements=[SimpleNamespace(id=i, web_name=f"P{i}") for i in range(1, 5)])


def test_report_scores_finished_gameweeks_only():
    log = {"19": entry([1, 2], [3, 4]), "20": entry([1, 2], [3, 4]), "21": entry([1], [3])}
    text = model_test.report(log, {19: {1: 2, 2: 4, 3: 10, 4: 6}, 20: {1: 6, 2: 0, 3: 2}}, FEED)
    assert "captain P1 2" in text and "captain P3 10" in text
    assert "Recent form: top 10 3.00, captain 4.00" in text
    assert "Match model: top 10 4.50, captain 6.00" in text
    assert "Not finished yet: GW21" in text


def test_report_skips_captains_when_the_team_was_unknown():
    unknown = entry([1, 2], [3, 4])
    for pick in unknown["picks"].values():
        pick["captain"] = None
    text = model_test.report({"19": unknown}, {19: {1: 2}}, FEED)
    assert "captain" not in text.split("\n", 1)[1]


def test_models_command_saves_players_but_no_projections(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["models", "--sample"]) == 1
    assert "nothing was saved" in capsys.readouterr().err
    assert not (tmp_path / "sample-model-test.json").exists()

    monkeypatch.setattr(Matchups, "points", lambda self, player, gameweek: player.id / 100)
    assert cli.main(["models", "--sample"]) == 0
    saved = json.loads((tmp_path / "sample-model-test.json").read_text())
    (week,) = saved.values()
    for pick in week["picks"].values():
        assert set(pick) == {"captain", "top"}
        assert len(pick["top"]) == 10 and all(type(item) is int for item in pick["top"])
        assert pick["captain"] is not None
    assert "Saved for GW" in capsys.readouterr().out


def test_nothing_is_saved_for_a_gameweek_whose_deadline_has_passed():
    with sample.sample_client() as client:
        feed, fixtures = client.bootstrap().data, client.fixtures().data
    passed = next(event for event in feed.events if event.is_next).deadline_time
    with pytest.raises(ValueError, match="nothing was saved"):
        model_test.choose(feed, fixtures, [], sample.SAMPLE_NOW, passed)
