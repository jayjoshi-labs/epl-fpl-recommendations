import httpx
import pytest

from fpl_agent import cli, sample, settings
from fpl_agent.client import FeedError, FplClient
from fpl_agent.sample import SAMPLE_LIMITS, SAMPLE_NOW, SAMPLES, sample_client


def test_sample_status(capsys):
    assert cli.main(["status", "--sample"]) == 0
    output = capsys.readouterr().out
    assert output.startswith("SAMPLE DATA")
    assert "GW19: Fri 4 Jan 2030, 12:30PM ET" in output
    assert "Squad at the GW17 deadline" in output
    assert "A Free Hit was played after GW17" in output
    assert output.count("(C)") == output.count("(V)") == 1
    assert "chance not given: Being assessed after illness" in output


def test_status_without_a_team_id():
    with sample_client() as client:
        report = cli.status_report(client, None, SAMPLE_NOW, SAMPLE_LIMITS)
    assert "No squad shown: set FPL_TEAM_ID" in report


def test_a_failed_check_says_make_no_transfer(monkeypatch, capsys):
    def fail(*_args):
        raise FeedError("fixtures/ returned no data")

    monkeypatch.setattr(cli, "status_report", fail)
    assert cli.main(["status", "--sample"]) == 1
    assert "make no transfer" in capsys.readouterr().err


def test_sample_check_passes(capsys):
    assert cli.main(["check", "--sample"]) == 0
    output = capsys.readouterr().out
    assert "PASSED" in output
    assert "Player018 (5.6m) to Player048 (4.3m)" in output
    assert "Free transfers used: 1 of 1. Points cost: 0" in output
    assert "Bank after: 2.6m" in output
    assert "Squad matches FPL's record from the GW17 deadline" in output


def check_edited(tmp_path, team_edit=("", ""), plan_edit=("", ""), team_id=1):
    for name, edit in (("my_team.yaml", team_edit), ("plan.yaml", plan_edit)):
        (tmp_path / name).write_text((SAMPLES / name).read_text().replace(*edit))
    with sample_client() as client:
        return cli.check_report(client, team_id, SAMPLE_NOW, SAMPLE_LIMITS, tmp_path)


def test_failed_check_says_no_transfer_and_why(tmp_path):
    text, passed = check_edited(tmp_path, plan_edit=("captain: Player165", "captain: Player068"))
    assert not passed
    assert "FAILED: make no transfer" in text
    assert "captain Player068 is not in the starting 11" in text


def test_a_squad_that_differs_from_fpl_is_pointed_out(tmp_path):
    text, _ = check_edited(
        tmp_path, team_edit=("Player167, selling_price: 7.0", "17, selling_price: 5.7")
    )
    assert "Out: Player167. In: Player017. Confirm" in text


def test_check_without_a_team_id_says_the_squad_was_not_compared(tmp_path):
    text, passed = check_edited(tmp_path, team_id=None)
    assert passed
    assert "Squad not compared with FPL" in text


def test_config_file_sets_the_age_limit():
    assert settings.limits().max_age_hours == 6


@pytest.mark.parametrize("value", ["0", "-1", "true", "soon"])
def test_bad_age_limit_is_rejected(tmp_path, value):
    path = tmp_path / "config.yaml"
    path.write_text(f"data:\n  max_age_hours: {value}\n")
    with pytest.raises(ValueError):
        settings.limits(path)


def test_team_id_comes_from_the_environment_then_the_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    monkeypatch.delenv("FPL_TEAM_ID", raising=False)
    assert settings.team_id(env_file) is None
    env_file.write_text("# comment\nFPL_TEAM_ID=\n")
    assert settings.team_id(env_file) is None
    env_file.write_text("FPL_TEAM_ID = '42'\n")
    assert settings.team_id(env_file) == 42
    monkeypatch.setenv("FPL_TEAM_ID", "7")
    assert settings.team_id(env_file) == 7
    monkeypatch.setenv("FPL_TEAM_ID", "seven")
    with pytest.raises(ValueError):
        settings.team_id(env_file)


def aged_client(part, hours):
    """The sample feed, with one kind of page served from an old web cache."""

    def respond(request):
        response = sample._respond(request)
        if part in request.url.path:
            response.headers["Age"] = str(hours * 3600)
        return response

    return FplClient(httpx.MockTransport(respond), clock=lambda: SAMPLE_NOW)


def test_an_old_copy_of_a_past_squad_is_fine():
    with aged_client("/picks/", 30) as client:
        assert "Squad at the GW17 deadline" in cli.status_report(
            client, 1, SAMPLE_NOW, SAMPLE_LIMITS
        )
        text, passed = cli.check_report(client, 1, SAMPLE_NOW, SAMPLE_LIMITS, SAMPLES)
    assert passed
    assert "Squad matches" in text


@pytest.mark.parametrize("part", ["/history/", "/bootstrap-static/"])
def test_old_copies_of_changing_data_are_refused(part):
    with aged_client(part, 7) as client, pytest.raises(FeedError, match="hours old"):
        cli.check_report(client, 1, SAMPLE_NOW, SAMPLE_LIMITS, SAMPLES)
