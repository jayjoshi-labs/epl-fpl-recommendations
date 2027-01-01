"""Read-only client for the public FPL feed.

It only sends GET requests to public endpoints. It has no login, sends no credentials, and has no
way to change a team.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from .models import (
    Bootstrap,
    EntryHistory,
    Fixture,
    LiveGameweek,
    Picks,
    PlayerSummary,
    TransferRecord,
)

BASE_URL = "https://fantasy.premierleague.com/api/"
RETRY_STATUSES = {429, 500, 502, 503, 504}
RETRY_WAITS = (1.0, 3.0)  # seconds before the second and third attempts
FIXTURES = TypeAdapter(list[Fixture])
TRANSFERS = TypeAdapter(list[TransferRecord])


class FeedError(Exception):
    """The feed could not be read or cannot be trusted. Recommend no transfer."""


class StaleDataError(FeedError):
    """The data is older than config.yaml allows."""


@dataclass(frozen=True)
class Fetched[T]:
    data: T
    as_of: datetime  # UTC. When FPL produced the data, allowing for time spent in a web cache
    source: str

    def require_fresh(self, max_age_hours: float, now: datetime) -> None:
        age = now - self.as_of
        if age > timedelta(hours=max_age_hours):
            hours = age.total_seconds() / 3600
            raise StaleDataError(f"{self.source} is {hours:.1f} hours old, limit {max_age_hours:g}")


class FplClient:
    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._clock = clock
        self._sleep = sleep
        self._http = httpx.Client(
            base_url=BASE_URL,
            headers={"User-Agent": "fpl-agent/0.1", "Accept": "application/json"},
            timeout=20,
            follow_redirects=False,
            transport=transport,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._http.close()

    def bootstrap(self) -> Fetched[Bootstrap]:
        return self._get("bootstrap-static/", Bootstrap)

    def fixtures(self) -> Fetched[list[Fixture]]:
        return self._get("fixtures/", FIXTURES)

    def player_summary(self, player_id: int) -> Fetched[PlayerSummary]:
        return self._get(f"element-summary/{_positive(player_id)}/", PlayerSummary)

    def gameweek_points(self, gameweek: int) -> Fetched[LiveGameweek]:
        return self._get(f"event/{_positive(gameweek)}/live/", LiveGameweek)

    def entry_history(self, team_id: int) -> Fetched[EntryHistory]:
        return self._get(f"entry/{_positive(team_id)}/history/", EntryHistory)

    def entry_transfers(self, team_id: int) -> Fetched[list[TransferRecord]]:
        """Every transfer up to the last deadline. A team that never made one has an empty list."""
        path = f"entry/{_positive(team_id)}/transfers/"
        return self._get(path, TRANSFERS, allow_empty=True)

    def picks(self, team_id: int, gameweek: int) -> Fetched[Picks]:
        """The squad at one deadline, which may be a temporary Free Hit squad."""
        path = f"entry/{_positive(team_id)}/event/{_positive(gameweek)}/picks/"
        fetched = self._get(path, Picks)
        returned = fetched.data.entry_history.event
        if returned != gameweek:
            raise FeedError(f"{path} returned gameweek {returned}, asked for {gameweek}")
        return fetched

    def lasting_picks(self, team_id: int, gameweek: int) -> Fetched[Picks]:
        """The latest squad, up to this gameweek, that carries over to the next one.

        A Free Hit squad reverts after its gameweek, so the squad before it is the real one.
        """
        for candidate in range(gameweek, 0, -1):
            fetched = self.picks(team_id, candidate)
            if not fetched.data.is_free_hit:
                return fetched
        raise FeedError(f"no lasting squad found up to gameweek {gameweek}")

    def _get[T](
        self, path: str, schema: type[T] | TypeAdapter[T], allow_empty: bool = False
    ) -> Fetched[T]:
        response = self._request(path)
        as_of = self._clock() - timedelta(seconds=_cache_age(response))
        try:
            payload = response.json()
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise FeedError(f"{path} did not return JSON") from error
        # A bad gameweek number can come back as 200 with an empty list.
        if not payload and not (allow_empty and payload == []):
            raise FeedError(f"{path} returned no data")
        try:
            if isinstance(schema, type) and issubclass(schema, BaseModel):
                data = schema.model_validate(payload)
            else:
                data = schema.validate_python(payload)
        except ValidationError as error:
            raise FeedError(f"{path} failed validation: {_first_problem(error)}") from error
        return Fetched(data=data, as_of=as_of, source=f"FPL {path}")

    def _request(self, path: str) -> httpx.Response:
        for wait in (*RETRY_WAITS, None):
            try:
                response = self._http.get(path)
            except httpx.TransportError as error:
                problem, cause = f"{path} could not be reached: {error}", error
            else:
                if response.status_code == 200:
                    return response
                problem, cause = f"{path} returned HTTP {response.status_code}", None
                if response.status_code not in RETRY_STATUSES:
                    raise FeedError(problem)
            if wait is None:
                raise FeedError(problem) from cause
            self._sleep(wait)
        raise AssertionError("unreachable")


def check_fixtures(bootstrap: Bootstrap, fixtures: list[Fixture]) -> None:
    """Both feeds must describe the same season."""
    team_ids = {team.id for team in bootstrap.teams}
    gameweeks = {event.id for event in bootstrap.events}
    for fixture in fixtures:
        if not {fixture.team_h, fixture.team_a} <= team_ids:
            raise FeedError(f"fixture {fixture.id} has an unknown team")
        if fixture.event is not None and fixture.event not in gameweeks:
            raise FeedError(f"fixture {fixture.id} has unknown gameweek {fixture.event}")


def _positive(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"expected a positive whole number, got {value!r}")
    return value


def _cache_age(response: httpx.Response) -> int:
    age = response.headers.get("Age", "0")
    return int(age) if age.isdecimal() else 0


def _first_problem(error: ValidationError) -> str:
    problems = error.errors()
    where = ".".join(str(part) for part in problems[0]["loc"]) or "response"
    more = f" (and {len(problems) - 1} more)" if len(problems) > 1 else ""
    return f"{where}: {problems[0]['msg']}{more}"
