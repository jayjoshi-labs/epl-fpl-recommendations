"""Typed views of the FPL feed.

The feed is unofficial and undocumented, so anything the agent relies on is validated here and
unknown fields are ignored. Prices stay in tenths of a million, as integers, to keep sums exact.
"""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, model_validator

UtcDatetime = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]
Number = Annotated[float, Field(allow_inf_nan=False)]  # the feed sends many numbers as strings
Percent = Annotated[int, Field(ge=0, le=100)]

POSITIONS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
SQUAD_SIZE = 15
STATUS_TEXT = {
    "a": "available",
    "d": "doubtful",
    "i": "injured",
    "n": "not eligible",
    "s": "suspended",
    "u": "unavailable",
}


def format_price(tenths: int) -> str:
    return f"{tenths // 10}.{tenths % 10}m"


class FeedModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")


class Team(FeedModel):
    id: int
    name: str
    short_name: str


class Gameweek(FeedModel):
    id: int
    name: str
    deadline_time: UtcDatetime
    finished: bool
    is_next: bool


class Player(FeedModel):
    id: int
    web_name: str
    first_name: str
    second_name: str
    team: int
    element_type: Literal[1, 2, 3, 4]
    now_cost: int = Field(gt=0)
    cost_change_start: int  # since the season began
    status: Literal["a", "d", "i", "n", "s", "u"]
    news: str
    chance_of_playing_next_round: Percent | None
    form: Number
    ep_next: Number | None
    total_points: int
    goals_scored: int = Field(ge=0)
    assists: int = Field(ge=0)
    penalties_order: int | None  # 1 takes them
    expected_goals: Number
    expected_assists: Number
    selected_by_percent: Number
    minutes: int = Field(ge=0)
    yellow_cards: int = Field(ge=0)
    bonus: int
    saves: int = Field(ge=0)
    defensive_contribution: int = Field(ge=0)
    can_select: bool  # False once a player has left the league

    @property
    def position(self) -> str:
        return POSITIONS[self.element_type]

    @property
    def is_flagged(self) -> bool:
        """True if status, chance or news gives any reason to look closer.

        The chance is often null, so it is never enough on its own.
        """
        chance = self.chance_of_playing_next_round
        return self.status != "a" or (chance is not None and chance < 100) or bool(self.news)

    @property
    def flag_text(self) -> str:
        if not self.is_flagged:
            return ""
        chance = self.chance_of_playing_next_round
        chance_text = "chance not given" if chance is None else f"{chance}% chance"
        return f"{STATUS_TEXT[self.status]}, {chance_text}: {self.news or 'no news given'}"


class ChipWindow(FeedModel):
    name: str
    number: int  # how many times it can be played in this window
    start_event: int
    stop_event: int


class PositionRules(FeedModel):
    id: int
    squad_select: int
    squad_min_play: int
    squad_max_play: int


class GameSettings(FeedModel):
    squad_squadsize: int
    squad_squadplay: int
    squad_team_limit: int
    transfers_sell_on_fee: Number
    element_sell_at_purchase_price: bool
    max_extra_free_transfers: int


class Bootstrap(FeedModel):
    events: list[Gameweek] = Field(min_length=1)
    teams: list[Team] = Field(min_length=1)
    elements: list[Player] = Field(min_length=1)
    chips: list[ChipWindow] = Field(min_length=1)
    element_types: list[PositionRules] = Field(min_length=1)
    game_settings: GameSettings

    @model_validator(mode="after")
    def _check_references(self):
        for label, rows in (
            ("gameweek", self.events),
            ("team", self.teams),
            ("player", self.elements),
        ):
            if len({row.id for row in rows}) != len(rows):
                raise ValueError(f"duplicate {label} ids")
        team_ids = {team.id for team in self.teams}
        for player in self.elements:
            if player.team not in team_ids:
                raise ValueError(f"player {player.id} has unknown team {player.team}")
        return self

    def upcoming_gameweeks(self, now: datetime) -> list[Gameweek]:
        """Gameweeks still open for changes, soonest first.

        Uses the deadlines themselves, not the feed's is_next marker, which can lag.
        """
        return sorted(
            (event for event in self.events if event.deadline_time > now),
            key=lambda event: event.deadline_time,
        )

    def last_locked_gameweek(self, now: datetime) -> Gameweek | None:
        locked = [event for event in self.events if event.deadline_time <= now]
        return max(locked, key=lambda event: event.deadline_time, default=None)


class Fixture(FeedModel):
    id: int
    event: int | None  # null while a postponed match has no new gameweek
    kickoff_time: UtcDatetime | None
    team_h: int
    team_a: int
    team_h_score: int | None
    team_a_score: int | None
    team_h_difficulty: int
    team_a_difficulty: int
    started: bool | None
    finished: bool
    finished_provisional: bool


class PlayerFixture(FeedModel):
    id: int
    event: int | None
    kickoff_time: UtcDatetime | None
    is_home: bool
    difficulty: int


class PlayerMatch(FeedModel):
    fixture: int
    round: int
    kickoff_time: UtcDatetime
    opponent_team: int
    was_home: bool
    minutes: int = Field(ge=0)
    total_points: int
    expected_goals: Number
    expected_assists: Number


class LiveStats(FeedModel):
    total_points: int


class LivePlayer(FeedModel):
    id: int
    stats: LiveStats


class LiveGameweek(FeedModel):
    elements: list[LivePlayer] = Field(min_length=1)


class PlayerSummary(FeedModel):
    fixtures: list[PlayerFixture]
    history: list[PlayerMatch]

    @model_validator(mode="after")
    def _check_not_empty(self):
        if not self.fixtures and not self.history:
            raise ValueError("no fixtures and no history")
        return self


class EntryGameweek(FeedModel):
    event: int
    points: int
    total_points: int
    bank: int = Field(ge=0)
    value: int = Field(ge=0)
    event_transfers: int = Field(ge=0)
    event_transfers_cost: int = Field(ge=0)


class ChipPlay(FeedModel):
    name: str
    event: int


class EntryHistory(FeedModel):
    current: list[EntryGameweek] = Field(min_length=1)
    chips: list[ChipPlay]


class TransferRecord(FeedModel):
    element_in: int
    element_in_cost: int = Field(gt=0)
    element_out: int
    element_out_cost: int = Field(gt=0)
    event: int
    time: UtcDatetime


class Pick(FeedModel):
    element: int
    position: int = Field(ge=1, le=SQUAD_SIZE)
    multiplier: int = Field(ge=0, le=3)
    is_captain: bool
    is_vice_captain: bool


class Picks(FeedModel):
    """A squad as it stood at one deadline. Later transfers are not included."""

    active_chip: str | None
    entry_history: EntryGameweek
    picks: list[Pick] = Field(min_length=SQUAD_SIZE, max_length=SQUAD_SIZE)

    @model_validator(mode="after")
    def _check_squad(self):
        if len({pick.element for pick in self.picks}) != SQUAD_SIZE:
            raise ValueError("the same player is picked twice")
        if len({pick.position for pick in self.picks}) != SQUAD_SIZE:
            raise ValueError("two players share a squad position")
        captains = [pick.element for pick in self.picks if pick.is_captain]
        vices = [pick.element for pick in self.picks if pick.is_vice_captain]
        if len(captains) != 1 or len(vices) != 1 or captains == vices:
            raise ValueError("expected one captain and a different vice-captain")
        return self

    @property
    def is_free_hit(self) -> bool:
        return self.active_chip == "freehit"
