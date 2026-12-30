"""Reads the two files typed by hand: the current team and the plan to check.

Mistakes here are likely, so names must match exactly one player and nothing is guessed.
"""

import re
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from .models import SQUAD_SIZE, Bootstrap, Player
from .rules import Plan, TeamState, Transfer, selling_price, simplify_name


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
