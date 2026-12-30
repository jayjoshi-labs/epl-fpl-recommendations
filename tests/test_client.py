import copy
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from fpl_agent import client as client_module
from fpl_agent.client import FeedError, FplClient, StaleDataError, check_fixtures
from fpl_agent.sample import SAMPLE_NOW, SAMPLES, sample_client


def load(name):
    return json.loads((SAMPLES / f"{name}.json").read_text())


def client_for(*responses, waits=None):
    """A client that gets these responses in order, then repeats the last one."""
    queue = list(responses)

    def respond(_request):
        response = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(response, Exception):
            raise response
        return response

    sleep = (waits if waits is not None else []).append
    return FplClient(httpx.MockTransport(respond), clock=lambda: SAMPLE_NOW, sleep=sleep)


def ok(payload, **headers):
    return httpx.Response(200, json=payload, headers=headers)


def test_every_endpoint_reads_the_sample_feed():
    with sample_client() as client:
        bootstrap = client.bootstrap().data
        fixtures = client.fixtures().data
        check_fixtures(bootstrap, fixtures)
        assert len(bootstrap.teams) == 20
        assert len(fixtures) == 380
        assert client.player_summary(1).data.history[0].expected_goals == 0.1
        assert client.entry_history(1).data.chips[0].name == "freehit"
        assert client.picks(1, 17).data.entry_history.bank == 13


def test_requests_are_get_only_with_trailing_slash_and_no_credentials():
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(404)

    with FplClient(httpx.MockTransport(respond)) as client:
        for call in (
            client.bootstrap,
            client.fixtures,
            lambda: client.player_summary(7),
            lambda: client.entry_history(8),
            lambda: client.picks(8, 9),
        ):
            with pytest.raises(FeedError):
                call()
    assert [str(request.url).removeprefix(client_module.BASE_URL) for request in seen] == [
        "bootstrap-static/",
        "fixtures/",
        "element-summary/7/",
        "entry/8/history/",
        "entry/8/event/9/picks/",
    ]
    for request in seen:
        assert request.method == "GET"
        assert request.url.host == "fantasy.premierleague.com"
        assert "authorization" not in request.headers
        assert "cookie" not in request.headers


@pytest.mark.parametrize("body", ["[]", "{}", "null"])
def test_empty_200_is_a_failure(body):
    with pytest.raises(FeedError, match="no data"):
        client_for(httpx.Response(200, text=body)).fixtures()


def test_non_json_200_is_a_failure():
    page = httpx.Response(200, text="<html>The game is being updated.</html>")
    with pytest.raises(FeedError, match="did not return JSON"):
        client_for(page).bootstrap()


def test_missing_field_is_named():
    feed = load("bootstrap-static")
    del feed["elements"][0]["status"]
    with pytest.raises(FeedError, match=r"elements\.0\.status"):
        client_for(ok(feed)).bootstrap()


@pytest.mark.parametrize(
    ("field", "value"),
    [("now_cost", 0), ("status", "z"), ("element_type", 5), ("form", "nan"), ("team", 99)],
)
def test_bad_player_values_are_rejected(field, value):
    feed = load("bootstrap-static")
    feed["elements"][0][field] = value
    with pytest.raises(FeedError, match="failed validation"):
        client_for(ok(feed)).bootstrap()


def test_duplicate_players_are_rejected():
    feed = load("bootstrap-static")
    feed["elements"].append(feed["elements"][0])
    with pytest.raises(FeedError, match="duplicate player ids"):
        client_for(ok(feed)).bootstrap()


def test_deadline_without_a_time_zone_is_rejected():
    feed = load("bootstrap-static")
    feed["events"][0]["deadline_time"] = "2029-08-10T17:30:00"
    with pytest.raises(FeedError, match="deadline_time"):
        client_for(ok(feed)).bootstrap()


def test_temporary_errors_are_retried():
    waits = []
    client = client_for(
        httpx.Response(503), httpx.ConnectError("down"), ok(load("fixtures")), waits=waits
    )
    assert len(client.fixtures().data) == 380
    assert waits == [1.0, 3.0]


def test_retries_give_up():
    waits = []
    with pytest.raises(FeedError, match="HTTP 503"):
        client_for(httpx.Response(503), waits=waits).fixtures()
    assert waits == [1.0, 3.0]


@pytest.mark.parametrize("status", [302, 403, 404])
def test_other_errors_are_not_retried(status):
    waits = []
    with pytest.raises(FeedError, match=f"HTTP {status}"):
        client_for(httpx.Response(status), waits=waits).fixtures()
    assert waits == []


@pytest.mark.parametrize("bad_id", [0, -1, "12", True, None])
def test_bad_ids_never_reach_the_network(bad_id):
    with pytest.raises(ValueError):
        client_for(AssertionError("sent a request")).entry_history(bad_id)


def test_time_spent_in_a_web_cache_counts_towards_age():
    fetched = client_for(ok(load("fixtures"), Age="7200")).fixtures()
    assert fetched.as_of == SAMPLE_NOW - timedelta(hours=2)


def test_six_hours_is_allowed_and_a_second_more_is_not():
    fetched = client_for(ok(load("fixtures"))).fixtures()
    limit = SAMPLE_NOW + timedelta(hours=6)
    fetched.require_fresh(6, limit)
    with pytest.raises(StaleDataError):
        fetched.require_fresh(6, limit + timedelta(seconds=1))


def test_picks_for_another_gameweek_are_rejected():
    with pytest.raises(FeedError, match="returned gameweek 17, asked for 16"):
        client_for(ok(load("entry-1-event-17-picks"))).picks(1, 16)


def _drop_one(picks):
    picks.pop()


def _repeat_player(picks):
    picks[0]["element"] = picks[1]["element"]


def _repeat_position(picks):
    picks[0]["position"] = picks[1]["position"]


def _no_captain(picks):
    for pick in picks:
        pick["is_captain"] = False


@pytest.mark.parametrize("damage", [_drop_one, _repeat_player, _repeat_position, _no_captain])
def test_broken_squads_are_rejected(damage):
    payload = load("entry-1-event-17-picks")
    damage(payload["picks"])
    with pytest.raises(FeedError, match="failed validation"):
        client_for(ok(payload)).picks(1, 17)


def test_lasting_picks_skip_a_free_hit_squad():
    with sample_client() as client:
        assert client.picks(1, 18).data.is_free_hit
        lasting = client.lasting_picks(1, 18).data
    assert lasting.entry_history.event == 17
    assert not lasting.is_free_hit


@pytest.mark.parametrize(("field", "value"), [("team_h", 99), ("event", 99)])
def test_fixtures_must_match_the_bootstrap_feed(field, value):
    with sample_client() as client:
        bootstrap = client.bootstrap().data
    payload = copy.deepcopy(load("fixtures"))
    payload[0][field] = value
    with pytest.raises(FeedError, match="unknown"):
        check_fixtures(bootstrap, client_for(ok(payload)).fixtures().data)


def test_default_clock_is_utc():
    client = FplClient(httpx.MockTransport(lambda _request: ok(load("fixtures"))))
    before = datetime.now(UTC)
    as_of = client.fixtures().as_of
    assert before <= as_of <= datetime.now(UTC)
