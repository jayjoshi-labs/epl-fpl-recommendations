"""fpl-agent status: fetch the feed, check it, and show deadlines, squad and flags."""

import argparse
import sys
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from . import sample, settings
from .client import FeedError, FplClient, check_fixtures
from .models import POSITIONS, Bootstrap, Picks, Player, format_price

EASTERN = ZoneInfo("America/New_York")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fpl-agent", description="Read-only FPL data check")
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status", help="show deadlines, squad and flags")
    status.add_argument("--team-id", type=int, help="overrides FPL_TEAM_ID")
    status.add_argument("--sample", action="store_true", help="use made-up data, no network")
    args = parser.parse_args(argv)
    try:
        if args.sample:
            print("SAMPLE DATA: made-up clubs, players and dates\n")
            with sample.sample_client() as client:
                print(status_report(client, sample.SAMPLE_TEAM_ID, sample.SAMPLE_NOW))
        else:
            team_id = args.team_id if args.team_id is not None else settings.team_id()
            with FplClient() as client:
                print(status_report(client, team_id, datetime.now(UTC)))
    except (FeedError, ValueError) as error:
        print(f"Check failed, so make no transfer on this data. {error}", file=sys.stderr)
        return 1
    return 0


def status_report(client: FplClient, team_id: int | None, now: datetime) -> str:
    max_age = settings.max_age_hours()
    bootstrap, fixtures = client.bootstrap(), client.fixtures()
    for fetched in (bootstrap, fixtures):
        fetched.require_fresh(max_age, now)
    feed = bootstrap.data
    check_fixtures(feed, fixtures.data)

    oldest = min(bootstrap.as_of, fixtures.as_of)
    lines = [
        f"Data as of {_eastern(oldest)}",
        f"{len(feed.elements)} players, {len(feed.teams)} clubs, {len(fixtures.data)} fixtures",
        "",
        "Next deadlines",
    ]
    upcoming = feed.upcoming_gameweeks(now)[:3]
    lines += [f"  GW{event.id}: {_eastern(event.deadline_time)}" for event in upcoming]
    if not upcoming:
        lines.append("  None left this season")

    locked = feed.last_locked_gameweek(now)
    lines.append("")
    if team_id is None:
        lines.append("No squad shown: set FPL_TEAM_ID in .env or pass --team-id")
    elif locked is None:
        lines.append("No squad shown: the first deadline has not passed")
    else:
        picks = client.lasting_picks(team_id, locked.id)
        picks.require_fresh(max_age, now)
        lines += _squad_lines(feed, picks.data, locked.id)
    return "\n".join(lines)


def _squad_lines(feed: Bootstrap, picks: Picks, locked_gameweek: int) -> list[str]:
    players = {player.id: player for player in feed.elements}
    clubs = {team.id: team.short_name for team in feed.teams}
    missing = [pick.element for pick in picks.picks if pick.element not in players]
    if missing:
        raise FeedError(f"squad has players missing from the feed: {missing}")

    gameweek = picks.entry_history.event
    lines = [f"Squad at the GW{gameweek} deadline"]
    if gameweek != locked_gameweek:
        lines.append(f"  A Free Hit was played after GW{gameweek}, so that squad is not shown")
    squad = [(pick, players[pick.element]) for pick in picks.picks]
    for position in POSITIONS.values():
        names = [
            _player_text(player, clubs, pick.is_captain, pick.is_vice_captain)
            for pick, player in squad
            if player.position == position
        ]
        lines.append(f"  {position}: {', '.join(names)}")
    lines.append(f"  Bank at that deadline: {format_price(picks.entry_history.bank)}")
    lines.append("  Transfers made since that deadline are not included. Confirm with Jay")

    lines += ["", "Flags in this squad"]
    flagged = [player for _, player in squad if player.is_flagged]
    lines += [f"  {player.web_name}: {player.flag_text}" for player in flagged]
    if not flagged:
        lines.append("  None")
    return lines


def _player_text(player: Player, clubs: dict[int, str], captain: bool, vice: bool) -> str:
    mark = " (C)" if captain else " (V)" if vice else ""
    return f"{player.web_name}{mark} [{clubs[player.team]} {format_price(player.now_cost)}]"


def _eastern(moment: datetime) -> str:
    local = moment.astimezone(EASTERN)
    return f"{local:%a} {local.day} {local:%b %Y}, {local:%I:%M%p} ET".replace(", 0", ", ")
