"""Reads the files typed by hand: the current team, the plan to check, and projections.

Mistakes here are likely, so names must match exactly one player and nothing is guessed.
"""

import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from .advice import Choices, WatchedMove
from .compare import Comparison
from .models import SQUAD_SIZE, Bootstrap, Player
from .projections import FPL_SOURCE, Projection
from .rules import Plan, TeamState, Transfer, selling_price, simplify_name
from .team import Confirmation, RecentMove


class InputError(ValueError):
    """A hand-typed file is missing or has a mistake."""


def _to_tenths(millions: float) -> int:
    tenths = round(millions * 10)
    if abs(millions * 10 - tenths) > 1e-6:
        raise ValueError(f"{millions} is not a whole number of 0.1m steps")
    return tenths


Money = Annotated[float, Field(ge=0, allow_inf_nan=False), AfterValidator(_to_tenths)]
PlayerName = int | str  # an FPL id, "Haaland", or "Davis (Ipswich)" if a surname is shared


class InputModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class OwnedPlayer(InputModel):
    player: PlayerName
    selling_price: Money | None = None
    bought_at: Money | None = None

    @model_validator(mode="after")
    def _check_one_price(self):
        if (self.selling_price is None) == (self.bought_at is None):
            raise ValueError("give either selling_price or bought_at")
        return self


class TeamFile(InputModel):
    gameweek: int
    confirmed_at: AwareDatetime
    bank: Money
    free_transfers: int
    squad: list[OwnedPlayer] = Field(min_length=SQUAD_SIZE, max_length=SQUAD_SIZE)


class TransferLine(InputModel):
    out: PlayerName
    into: PlayerName = Field(alias="in")


class PlanFile(InputModel):
    transfers: list[TransferLine]
    chip: Literal["wildcard", "freehit", "bboost", "3xc"] | None
    starting: list[PlayerName]
    bench: list[PlayerName]
    captain: PlayerName
    vice_captain: PlayerName


def load_team(path: Path, feed: Bootstrap) -> TeamState:
    typed = _load(path, TeamFile)
    prices: dict[int, int] = {}
    for owned in typed.squad:
        player = find_player(feed, owned.player)
        if player.id in prices:
            raise InputError(f"{path.name}: {player.web_name} is listed twice")
        if owned.bought_at is not None:
            prices[player.id] = selling_price(owned.bought_at, player.now_cost)
        else:
            prices[player.id] = owned.selling_price
    return TeamState(
        gameweek=typed.gameweek,
        confirmed_at=typed.confirmed_at,
        bank=typed.bank,
        free_transfers=typed.free_transfers,
        selling_prices=prices,
    )


class MoveLine(TransferLine):
    paid: Money | None = None


class MovesFile(InputModel):
    gameweek: int
    confirmed_at: AwareDatetime
    moves: list[MoveLine]
    bank: Money | None = None
    free_transfers: int | None = None


def load_moves(path: Path, feed: Bootstrap) -> Confirmation:
    typed = _load(path, MovesFile)
    moves = [
        RecentMove(
            Transfer(find_player(feed, line.out).id, find_player(feed, line.into).id), line.paid
        )
        for line in typed.moves
    ]
    return Confirmation(typed.gameweek, typed.confirmed_at, moves, typed.bank, typed.free_transfers)


def load_plan(path: Path, feed: Bootstrap) -> Plan:
    typed = _load(path, PlanFile)

    def find(name: PlayerName) -> int:
        return find_player(feed, name).id

    return Plan(
        transfers=[Transfer(out=find(line.out), into=find(line.into)) for line in typed.transfers],
        chip=typed.chip,
        starting=[find(name) for name in typed.starting],
        bench=[find(name) for name in typed.bench],
        captain=find(typed.captain),
        vice_captain=find(typed.vice_captain),
    )


class WatchLine(TransferLine):
    when: str
    only_if: str


def load_watchlist(path: Path, feed: Bootstrap) -> list[WatchedMove]:
    """Optional ideas to show beside the advice."""
    if not path.exists():
        return []
    try:
        content = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        lines = TypeAdapter(list[WatchLine]).validate_python(content)
    except (yaml.YAMLError, ValidationError) as error:
        raise InputError(f"{path.name} has a mistake: {error}") from error
    return [
        WatchedMove(
            find_player(feed, line.out).id, find_player(feed, line.into).id, line.when, line.only_if
        )
        for line in lines
    ]


class ChoicesFile(InputModel):
    gameweek: int
    captain: PlayerName | None = None
    start: list[PlayerName] = []
    bench: list[PlayerName] = []


def load_choices(path: Path, feed: Bootstrap, gameweek: int) -> Choices:
    """The owner's own picks, if he made any for this gameweek."""
    if not path.exists():
        return Choices()
    typed = _load(path, ChoicesFile)
    if typed.gameweek != gameweek:
        return Choices()
    start, bench = (
        frozenset(find_player(feed, name).id for name in names)
        for names in (typed.start, typed.bench)
    )
    if start & bench:
        raise InputError(f"{path.name} has the same player starting and on the bench")
    captain = find_player(feed, typed.captain).id if typed.captain else None
    return Choices(captain, start, bench)


class ComparedLine(InputModel):
    player: PlayerName
    note: str


class ComparisonFile(InputModel):
    gameweek: int
    title: str
    verdict: str
    players: list[ComparedLine]


def load_comparison(path: Path, feed: Bootstrap, gameweek: int) -> Comparison | None:
    """An optional written comparison. One for another gameweek is out of date, so it is skipped."""
    if not path.exists():
        return None
    typed = _load(path, ComparisonFile)
    if typed.gameweek != gameweek:
        return None
    notes = [(find_player(feed, line.player).id, line.note) for line in typed.players]
    return Comparison(typed.title, typed.verdict, notes)


def load_projections(path: Path, feed: Bootstrap) -> list[Projection]:
    """One row per source and player. The file is optional, so a missing one is just empty."""
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        columns = [name.strip().lower() for name in reader.fieldnames or []]
        reader.fieldnames = columns
        _check_columns(path, columns)
        projections = []
        seen = set()
        try:
            for row in reader:
                if None in row or None in row.values():
                    raise InputError(f"has a different number of cells, expected {len(columns)}")
                if not any(cell.strip() for cell in row.values()):
                    continue
                found = _read_row(row, feed)
                if found:
                    key = (found[0].source.casefold(), found[0].player_id)
                    if key in seen:
                        raise InputError(f"repeats {row['player']!r} for {row['source']}")
                    seen.add(key)
                projections += found
        except (InputError, csv.Error) as error:
            raise InputError(f"{path.name} line {reader.line_num}: {error}") from error
    return projections


def _check_columns(path: Path, columns: list[str]) -> None:
    missing = [name for name in ("source", "captured_at", "player") if name not in columns]
    if missing:
        raise InputError(f"{path.name} needs a column named {missing[0]}")
    gameweeks = {name for name in columns if re.fullmatch(r"gw[1-9]\d?", name)}
    if not gameweeks:
        raise InputError(f"{path.name} needs at least one gameweek column, such as gw20")
    allowed = {"source", "captured_at", "player", *gameweeks, *(f"{gw}_mins" for gw in gameweeks)}
    for name in columns:
        if name not in allowed or columns.count(name) > 1:
            raise InputError(f"{path.name} has an unknown or repeated column: {name!r}")


def _read_row(row: dict[str, str], feed: Bootstrap) -> list[Projection]:
    source, name = row["source"].strip(), row["player"].strip()
    if not source:
        raise InputError("source is empty")
    if source.casefold() == FPL_SOURCE.casefold():
        raise InputError("FPL's own numbers are read from the feed, so do not type them")
    try:
        captured_at = datetime.fromisoformat(row["captured_at"].strip())
    except ValueError:
        captured_at = None
    if captured_at is None or captured_at.tzinfo is None:
        raise InputError("captured_at must look like 2026-12-31T09:00:00-05:00")

    player = find_player(feed, int(name) if name.isdecimal() else name)
    projections = []
    for column in row:
        if not re.fullmatch(r"gw\d+", column):
            continue
        points = _number(row[column], column, -10, 50)
        minutes = _number(row.get(f"{column}_mins", ""), f"{column}_mins", 0, 270)
        if points is not None:
            gameweek = int(column.removeprefix("gw"))
            projections.append(
                Projection(source, captured_at, player.id, gameweek, points, minutes)
            )
        elif minutes is not None:
            raise InputError(f"{column}_mins is filled in but {column} is empty")
    return projections


def _number(text: str, column: str, low: float, high: float) -> float | None:
    if not text.strip():
        return None
    try:
        value = float(text)
    except ValueError:
        raise InputError(f"{column} is not a number: {text!r}") from None
    if not low <= value <= high:  # also rejects nan
        raise InputError(f"{column} must be between {low} and {high}, got {text.strip()}")
    return value


def find_player(feed: Bootstrap, wanted: PlayerName) -> Player:
    if isinstance(wanted, int):
        matches = [player for player in feed.elements if player.id == wanted]
    else:
        name, club = re.fullmatch(r"(.*?)(?:\s*\(([^()]*)\))?", wanted.strip()).groups()
        clubs = {
            team.id
            for team in feed.teams
            if club is None
            or simplify_name(club) == simplify_name(team.short_name)
            # "Ipswich" is enough for "Ipswich Town"
            or f"{simplify_name(team.name)} ".startswith(f"{simplify_name(club)} ")
        }
        matches = [
            player
            for player in feed.elements
            if player.team in clubs
            and simplify_name(name)
            in (
                simplify_name(player.web_name),
                simplify_name(f"{player.first_name} {player.second_name}"),
            )
        ]
    if not matches:
        raise InputError(f"no player in the FPL feed matches {wanted!r}")
    if len(matches) > 1:
        clubs_by_id = {team.id: team.short_name for team in feed.teams}
        options = ", ".join(
            f"{player.web_name} ({clubs_by_id[player.team]}, id {player.id})" for player in matches
        )
        raise InputError(f"{wanted!r} matches more than one player: {options}")
    return matches[0]


def _load[T: BaseModel](path: Path, model: type[T]) -> T:
    try:
        content = yaml.safe_load(path.read_text(encoding="utf-8"))
        return model.model_validate(content)
    except FileNotFoundError:
        raise InputError(f"{path} does not exist. Copy samples/{path.name} and edit it") from None
    except yaml.YAMLError as error:
        raise InputError(f"{path.name} is not valid YAML: {error}") from error
    except ValidationError as error:
        problems = [
            f"{'.'.join(map(str, item['loc'])) or 'file'}: {item['msg']}" for item in error.errors()
        ]
        raise InputError(f"{path.name}: {'; '.join(problems)}") from error
