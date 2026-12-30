import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from fpl_agent import cli, sample
from fpl_agent.client import FeedError, FplClient
from fpl_agent.models import Bootstrap, EntryHistory, Picks, TransferRecord
from fpl_agent.rules import Transfer
from fpl_agent.sample import SAMPLE_LIMITS, SAMPLE_NOW, SAMPLES
from fpl_agent.team import Confirmation, RecentMove, TeamError, build_team, free_transfers_now


def load(name):
    return json.loads((SAMPLES / f"{name}.json").read_text())


FEED = Bootstrap.model_validate(load("bootstrap-static"))
PICKS = Picks.model_validate(load("entry-1-event-17-picks"))


def history(made, chips=(), costs=None):
    """made: transfers per gameweek, starting with GW1."""
    row = load("entry-1-history")["current"][0]
    weeks = [
        row
        | {"event": n, "event_transfers": count, "event_transfers_cost": (costs or {}).get(n, 0)}
        for n, count in enumerate(made, start=1)
    ]
    played = [{"name": name, "event": event} for event, name in chips]
    return EntryHistory.model_validate({"current": weeks, "chips": played})


def record(into, cost, event, out=299, day=1):
    return TransferRecord(
        element_in=into,
        element_in_cost=cost,
        element_out=out,
        element_out_cost=50,
        event=event,
        time=datetime(2029, 9, day, tzinfo=UTC),
    )


def confirm(*moves, gameweek=19, **typed):
    return Confirmation(gameweek, SAMPLE_NOW, moves, **typed)


def build(confirmed=None, made=(0,) * 18, records=(), chips=((18, "freehit"),)):
    past = history(made, chips)
    return build_team(FEED, PICKS, past, records, confirmed or confirm(), 5, 19)


@pytest.mark.parametrize(
    ("made", "chips", "expected"),
    [
        ([0], [], 1),
        ([0, 0], [], 2),
        ([0, 1], [], 1),
        ([0] * 10, [], 5),
        ([0, 0, 2, 0], [], 2),
        ([0, 0, 0, 0], [(4, "wildcard")], 3),  # kept, with none added
        ([0, 0, 0, 0], [(4, "freehit")], 3),
        ([0, 0, 0, 0], [(4, "bboost")], 4),
        # A real season: 1 free transfer was left after one move in the next gameweek.
        (
            [0, 0, 0, 0, 0, 1, 1, 2, 1, 3, 1, 0, 0, 1, 3, 0, 1, 0],
            [(3, "3xc"), (4, "wildcard"), (10, "bboost"), (18, "freehit")],
            2,
        ),
    ],
)
def test_free_transfers(made, chips, expected):
    assert free_transfers_now(history(made, chips), 5) == expected


def test_a_hit_uses_every_free_transfer():
    assert free_transfers_now(history([0, 3], costs={2: 8}), 5) == 1


def test_free_transfers_that_do_not_match_fpl_are_an_error():
    with pytest.raises(TeamError, match="GW2 cost 4"):
        free_transfers_now(history([0, 1], costs={2: 4}), 5)


def test_starting_price_is_used_for_players_never_bought():
    raw = load("bootstrap-static")
    raw["elements"][17] |= {"now_cost": 58, "cost_change_start": 5}
    feed = Bootstrap.model_validate(raw)
    built = build_team(feed, PICKS, history([0] * 18), [], confirm(), 5, 19)
    assert built.paid[18] == 53
    assert built.state.selling_prices[18] == 55


def test_the_latest_lasting_purchase_sets_the_price():
    made = [0] * 18
    made[4], made[9] = 1, 1
    records = [
        record(18, 50, 5, day=1),
        record(18, 54, 10, day=2),
        record(18, 40, 18, day=3),  # a Free Hit purchase, which does not last
    ]
    assert build(made=made, records=records).paid[18] == 54


def test_an_incomplete_transfer_list_is_an_error():
    made = [0] * 18
    made[4] = 1
    with pytest.raises(TeamError, match="lists 0 transfers for GW5 but counted 1"):
        build(made=made)


def test_a_recent_move_changes_squad_bank_and_free_transfers():
    built = build(confirm(RecentMove(Transfer(18, 48), 42)))
    state = built.state
    assert 18 not in state.selling_prices
    assert built.paid[48] == 42
    assert state.selling_prices[48] == 42  # now 4.3m, and half of 0.1m rounds down
    assert state.bank == 13 + 58 - 42
    assert state.free_transfers == build().state.free_transfers - 1
    assert "Added your move: Player018 to Player048" in built.notes


def test_a_move_without_a_price_uses_todays():
    assert build(confirm(RecentMove(Transfer(18, 48), None))).paid[48] == 43


def test_typed_bank_and_free_transfers_win_and_are_reported():
    built = build(confirm(bank=1, free_transfers=1))
    assert (built.state.bank, built.state.free_transfers) == (1, 1)
    assert any("Using your bank of 0.1m. Our sum gives 1.3m" in note for note in built.notes)
    assert any("Using your 1 free transfers" in note for note in built.notes)
    assert len(build(confirm(bank=13)).notes) == 1


@pytest.mark.parametrize(
    ("move", "problem"),
    [(Transfer(48, 63), "not in the squad"), (Transfer(18, 34), "already in the squad")],
)
def test_impossible_moves(move, problem):
    with pytest.raises(TeamError, match=problem):
        build(confirm(RecentMove(move, None)))


def test_moves_left_over_from_an_old_gameweek_are_refused():
    with pytest.raises(TeamError, match="is for GW18, but GW19 is next"):
        build(confirm(gameweek=18))


# The commands


def feed_client(records=(), age=0, weeks=18):
    def respond(request):
        if request.url.path.endswith("/transfers/"):
            return httpx.Response(200, json=list(records), headers={"Age": str(age)})
        if request.url.path.endswith("/history/"):
            data = load("entry-1-history")
            return httpx.Response(200, json=data | {"current": data["current"][:weeks]})
        return sample._respond(request)

    return FplClient(httpx.MockTransport(respond), clock=lambda: SAMPLE_NOW)


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "my_moves.yaml").write_text(
        (SAMPLES / "my_moves.example.yaml")
        .read_text()
        .replace("moves: []", "moves: [{out: Player018, in: Player048, paid: 4.3}]")
    )
    (tmp_path / "plan.yaml").write_text(
        (SAMPLES / "plan.yaml")
        .read_text()
        .replace("  - {out: Player018, in: Player048}\n", "")
        .replace("transfers:  ", "transfers: []  ")
    )
    return tmp_path


def test_team_and_check_commands(folder):
    with feed_client() as client:
        report = cli.team_report(client, 1, SAMPLE_NOW, SAMPLE_LIMITS, folder)
        text, passed = cli.check_report(client, 1, SAMPLE_NOW, SAMPLE_LIMITS, folder)
    assert "DEF Player048" in report
    assert "Player018 to Player048" in report
    assert passed
    assert "Squad built from FPL's GW17 record" in text


def test_a_transfer_list_from_before_the_deadline_is_refused(folder):
    age = int(timedelta(days=6).total_seconds())
    with feed_client(age=age) as client, pytest.raises(FeedError, match="before the GW18"):
        cli.team_report(client, 1, SAMPLE_NOW, SAMPLE_LIMITS, folder)


def test_history_that_has_not_caught_up_is_refused(folder):
    with feed_client(weeks=17) as client, pytest.raises(FeedError, match="does not include GW18"):
        cli.team_report(client, 1, SAMPLE_NOW, SAMPLE_LIMITS, folder)


def test_transfers_command():
    made = record(48, 43, 18, out=18).model_dump(mode="json")
    with feed_client([made]) as client:
        report = cli.transfers_report(client, 1, SAMPLE_NOW, SAMPLE_LIMITS)
    assert "GW18, Free Hit\n  Player018 (5.0m) to Player048 (4.3m)\nGW17: none" in report


def test_transfers_command_needs_an_id():
    with feed_client() as client, pytest.raises(ValueError, match="FPL_TEAM_ID"):
        cli.transfers_report(client, None, SAMPLE_NOW, SAMPLE_LIMITS)
