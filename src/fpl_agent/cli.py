"""Command line.

fpl-agent status: show deadlines, squad and flags.
fpl-agent check: test a plan against every rule before it is recommended.
"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import sample, settings
from .client import FeedError, FplClient, check_fixtures
from .inputs import load_plan, load_team
from .models import POSITIONS, Bootstrap, EntryHistory, Picks, Player, format_price
from .rules import Limits, Plan, TeamState, Verdict, check_plan

EASTERN = ZoneInfo("America/New_York")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fpl-agent", description="Read-only FPL adviser")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("status", "show deadlines, squad and flags"),
        ("check", "check inputs/my_team.yaml and inputs/plan.yaml against every rule"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--team-id", type=int, help="overrides FPL_TEAM_ID")
        command.add_argument("--sample", action="store_true", help="use made-up data, no network")
    args = parser.parse_args(argv)

    try:
        if args.sample:
            print("SAMPLE DATA: made-up clubs, players and dates\n")
            client, now, folder = sample.sample_client(), sample.SAMPLE_NOW, sample.SAMPLES
            team_id, limits = sample.SAMPLE_TEAM_ID, sample.SAMPLE_LIMITS
        else:
            client, now, folder = FplClient(), datetime.now(UTC), settings.ROOT / "inputs"
            team_id = args.team_id if args.team_id is not None else settings.team_id()
            limits = settings.limits()
        with client:
            if args.command == "status":
                print(status_report(client, team_id, now, limits))
                return 0
            text, passed = check_report(client, team_id, now, limits, folder)
            print(text)
            return 0 if passed else 1
    except (FeedError, ValueError) as error:
        print(f"Check failed, so make no transfer. {error}", file=sys.stderr)
        return 1


def status_report(client: FplClient, team_id: int | None, now: datetime, limits: Limits) -> str:
    max_age = limits.max_age_hours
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


def check_report(
    client: FplClient, team_id: int | None, now: datetime, limits: Limits, folder: Path
) -> tuple[str, bool]:
    bootstrap = client.bootstrap()
    bootstrap.require_fresh(limits.max_age_hours, now)
    feed = bootstrap.data
    team = load_team(folder / "my_team.yaml", feed)
    plan = load_plan(folder / "plan.yaml", feed)

    history: EntryHistory | None = None
    notes = []
    locked = feed.last_locked_gameweek(now)
    if team_id is None:
        notes.append("Squad not compared with FPL: no FPL_TEAM_ID set")
    elif locked is not None:
        fetched = client.entry_history(team_id)
        picks = client.lasting_picks(team_id, locked.id)
        for item in (fetched, picks):
            item.require_fresh(limits.max_age_hours, now)
        history = fetched.data
        notes += _changes_since_deadline(feed, picks.data, team)

    chips_played = history.chips if history else None
    verdict = check_plan(feed, team, plan, limits, now, chips_played)
    verdict.notes += notes
    lines = [f"Data as of {_eastern(bootstrap.as_of)}", ""]
    lines += _verdict_lines(feed, team, plan, verdict)
    return "\n".join(lines), verdict.ok


def _verdict_lines(feed: Bootstrap, team: TeamState, plan: Plan, verdict: Verdict) -> list[str]:
    names = {player.id: player.web_name for player in feed.elements}
    prices = {player.id: player.now_cost for player in feed.elements}
    if verdict.ok:
        lines = [f"PASSED: this GW{team.gameweek} plan is legal. Whether it is good is not scored"]
    else:
        lines = ["FAILED: make no transfer. Reasons:"]
        lines += [f"  {problem}" for problem in verdict.problems]

    lines += ["", "Plan"]
    for transfer in plan.transfers:
        sale = team.selling_prices.get(transfer.out)
        sale_text = format_price(sale) if sale is not None else "not owned"
        lines.append(
            f"  {names[transfer.out]} ({sale_text}) to "
            f"{names[transfer.into]} ({format_price(prices[transfer.into])})"
        )
    if not plan.transfers:
        lines.append("  Hold: no transfers")
    lines.append(
        f"  Free transfers used: {verdict.free_transfers_used} of {team.free_transfers}. "
        f"Points cost: {verdict.points_cost}"
    )
    if verdict.bank_after is not None and verdict.bank_after >= 0:
        lines.append(f"  Bank after: {format_price(verdict.bank_after)}")
    if verdict.next_free_transfers is not None:
        lines.append(f"  Free transfers next gameweek: {verdict.next_free_transfers}")
    for title, items in (("Flags for Jay", verdict.flags), ("Notes", verdict.notes)):
        if items:
            lines += ["", title, *(f"  {item}" for item in items)]
    return lines


def _changes_since_deadline(feed: Bootstrap, picks: Picks, team: TeamState) -> list[str]:
    names = {player.id: player.web_name for player in feed.elements}
    before, after = {pick.element for pick in picks.picks}, set(team.selling_prices)
    gameweek = picks.entry_history.event
    if before == after:
        return [f"Squad matches FPL's record from the GW{gameweek} deadline"]
    gone = ", ".join(sorted(names.get(player, str(player)) for player in before - after))
    new = ", ".join(sorted(names[player] for player in after - before))
    return [f"Squad differs from FPL's GW{gameweek} record. Out: {gone}. In: {new}. Confirm"]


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
