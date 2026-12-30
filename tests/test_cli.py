import pytest

from fpl_agent import cli, settings
from fpl_agent.client import FeedError
from fpl_agent.sample import SAMPLE_NOW, sample_client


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
        assert "No squad shown: set FPL_TEAM_ID" in cli.status_report(client, None, SAMPLE_NOW)


def test_a_failed_check_says_make_no_transfer(monkeypatch, capsys):
    def fail(*_args):
        raise FeedError("fixtures/ returned no data")

    monkeypatch.setattr(cli, "status_report", fail)
    assert cli.main(["status", "--sample"]) == 1
    assert "make no transfer" in capsys.readouterr().err


def test_config_file_sets_the_age_limit():
    assert settings.max_age_hours() == 6


@pytest.mark.parametrize("value", ["0", "-1", "true", "soon"])
def test_bad_age_limit_is_rejected(tmp_path, value):
    path = tmp_path / "config.yaml"
    path.write_text(f"data:\n  max_age_hours: {value}\n")
    with pytest.raises(ValueError):
        settings.max_age_hours(path)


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
