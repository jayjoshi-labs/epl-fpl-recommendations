"""Command line.

fpl-agent status: show deadlines, squad and flags.
fpl-agent check: test a plan against every rule before it is recommended.
fpl-agent projections: combine projected points and show where they fall short.
fpl-agent recommend: this week's advice. --publish also writes the web page.
"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import sample, settings, site
from .advice import Advice, Adviser
from .client import FeedError, FplClient, check_fixtures
from .inputs import load_plan, load_projections, load_team, load_watchlist
from .models import POSITIONS, Bootstrap, EntryHistory, Picks, Player, format_price
from .projections import ProjectionLimits, combine
from .rules import Limits, Plan, TeamState, Verdict, check_plan

PAGE = settings.ROOT / "docs" / "index.html"
EASTERN = ZoneInfo("America/New_York")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fpl-agent", description="Read-only FPL adviser")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("status", "show deadlines, squad and flags"),
        ("check", "check inputs/my_team.yaml and inputs/plan.yaml against every rule"),
        ("projections", "combine inputs/manual_projections.csv with FPL's own numbers"),
        ("recommend", "this week's advice"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--team-id", type=int, help="overrides FPL_TEAM_ID")
        command.add_argument("--sample", action="store_true", help="use made-up data, no network")
        if name == "recommend":
            command.add_argument(
                "--publish", action="store_true", help="write the web page to docs/index.html"
            )
    args = parser.parse_args(argv)

    try:
        if args.sample:
            print("SAMPLE DATA: made-up clubs, players and dates\n")
            client, now, folder = sample.sample_client(), sample.SAMPLE_NOW, sample.SAMPLES
            team_id, limits = sample.SAMPLE_TEAM_ID, sample.SAMPLE_LIMITS
            projection_limits = sample.SAMPLE_PROJECTION_LIMITS
            advice_limits = sample.SAMPLE_ADVICE_LIMITS
            watchlist = folder / "watchlist.yaml"
        else:
            client, now, folder = FplClient(), datetime.now(UTC), settings.ROOT / "inputs"
            team_id = args.team_id if args.team_id is not None else settings.team_id()
            limits = settings.limits()
            projection_limits = settings.projection_limits()
            advice_limits = settings.advice_limits()
            watchlist = settings.ROOT / "watchlist.yaml"
        with client:
            if args.command == "status":
                print(status_report(client, team_id, now, limits))
                return 0
            if args.command == "projections":
                print(projection_report(client, now, projection_limits, folder))
                return 0
            if args.command == "recommend":
                groups = (projection_limits, limits, advice_limits)
                adviser, advice, as_of = build_advice(
                    client, team_id, now, groups, folder, watchlist
                )
                print(advice_text(adviser, advice, as_of))
                if args.publish and not advice.verdict.ok:
                    print("\nPage not written, because a check failed")
                elif args.publish:
                    page = Path("sample-page.html") if args.sample else PAGE
                    page.write_text(site.render(adviser, advice, as_of, args.sample), "utf-8")
                    print(f"\nPage written to {page}")
                return 0 if advice.verdict.ok else 1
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
        # A squad is fixed once its deadline passes, so an old cached copy is still right.
        picks = client.lasting_picks(team_id, locked.id)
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
        # The history gains chips and must be recent. A squad is fixed once its deadline passes.
        fetched.require_fresh(limits.max_age_hours, now)
        history = fetched.data
        notes += _changes_since_deadline(feed, picks.data, team)

    chips_played = history.chips if history else None
    verdict = check_plan(feed, team, plan, limits, now, chips_played)
    verdict.notes += notes
    lines = [f"Data as of {_eastern(bootstrap.as_of)}", ""]
    lines += _verdict_lines(feed, team, plan, verdict)
    return "\n".join(lines), verdict.ok


def projection_report(
    client: FplClient, now: datetime, limits: ProjectionLimits, folder: Path
) -> str:
    bootstrap, fixtures = client.bootstrap(), client.fixtures()
    for fetched in (bootstrap, fixtures):
        fetched.require_fresh(limits.max_age_hours, now)
    feed = bootstrap.data
    check_fixtures(feed, fixtures.data)
    typed = load_projections(folder / "manual_projections.csv", feed)
    combined = combine(feed, fixtures.data, typed, bootstrap.as_of, limits, now)

    team_file = folder / "my_team.yaml"
    owned = set(load_team(team_file, feed).selling_prices) if team_file.exists() else set()
    shown = owned | {item.player_id for item in typed}
    players = {player.id: player for player in feed.elements}
    clubs = {team.id: team.short_name for team in feed.teams}

    lines = ["Sources"]
    lines += [f"  {name}: {_eastern(moment)}" for name, moment in combined.sources.items()]
    if not typed:
        lines.append("  No numbers in inputs/manual_projections.csv")
    if not shown:
        lines += ["", "No players to show: fill in my_team.yaml or manual_projections.csv"]

    header = "".join(f"{f'GW{gameweek}':>7}" for gameweek in combined.gameweeks)
    if shown:
        lines += ["", f"Projected points (* means fewer than {limits.min_sources} sources)"]
    for position in POSITIONS.values():
        group = [player for player in shown if players[player].position == position]
        if not group:
            continue
        lines.append(f"  {position:<24}{header}{'Total':>8}")
        # Players with a gap have no total, so they go last.
        group.sort(key=lambda player: _best_first(combined.total(player)))
        for player_id in group:
            weeks = combined.players[player_id]
            short = combined.short_gameweeks(player_id)
            cells = "".join(
                f"{_points(week.points) + ('*' if gameweek in short else ' '):>7}"
                for gameweek, week in weeks.items()
            )
            player = players[player_id]
            name = f"{player.web_name} ({clubs[player.team]})"
            lines.append(f"  {name:<24}{cells}{_points(combined.total(player_id)):>8}")

    differ = [
        f"  {players[player].web_name} {line}"
        for player in sorted(shown)
        for line in combined.disagreements(player)
    ]
    if differ:
        lines += ["", f"Sources differ by {limits.disagreement_points:g} points or more", *differ]
    short = [
        players[player].web_name for player in sorted(shown) if combined.short_gameweeks(player)
    ]
    if shown:
        lines += ["", "Ready for transfer advice"]
        ready = len(shown) - len(short)
        lines.append(f"  {ready} of {len(shown)} players have enough sources in every gameweek")
        if short:
            lines.append(f"  Not enough for a transfer: {', '.join(short)}")
    if combined.notes:
        lines += ["", "Notes", *(f"  {note}" for note in combined.notes)]
    return "\n".join(lines)


def _best_first(total: float | None) -> tuple[bool, float]:
    return total is None, -(total or 0)


def _points(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def build_advice(client, team_id, now, all_limits, folder, watchlist):
    projection_limits, limits, advice_limits = all_limits
    bootstrap, fixtures = client.bootstrap(), client.fixtures()
    for fetched in (bootstrap, fixtures):
        fetched.require_fresh(limits.max_age_hours, now)
    feed = bootstrap.data
    check_fixtures(feed, fixtures.data)
    typed = load_projections(folder / "manual_projections.csv", feed)
    combined = combine(feed, fixtures.data, typed, bootstrap.as_of, projection_limits, now)
    team = load_team(folder / "my_team.yaml", feed)
    chips = None
    if team_id is not None:
        history = client.entry_history(team_id)
        history.require_fresh(limits.max_age_hours, now)
        chips = history.data.chips
    adviser = Adviser(feed, fixtures.data, team, combined, limits, advice_limits, now, chips)
    advice = adviser.recommend(load_watchlist(watchlist, feed))
    return adviser, advice, min(bootstrap.as_of, fixtures.as_of)


def advice_text(adviser: Adviser, advice: Advice, as_of: datetime) -> str:
    players, plan, verdict = adviser.players, advice.plan, advice.verdict
    lines = [site.headline(adviser, advice), *(f"  {reason}" for reason in advice.reasons)]
    lines += [f"  Wait until {text} has finished" for text in advice.waits]
    lines += [f"  Main risk: {advice.risk}", "", f"Lineup for GW{advice.gameweek}"]

    def name(player_id: int) -> str:
        mark = {plan.captain: " (C)", plan.vice_captain: " (V)"}.get(player_id, "")
        points = adviser.points(player_id, advice.gameweek)
        return f"{players[player_id].web_name}{mark} {points:.1f}"

    for position in POSITIONS.values():
        group = [name(i) for i in plan.starting if players[i].position == position]
        lines.append(f"  {position}: {', '.join(group)}")
    lines.append(f"  Bench: {', '.join(name(i) for i in plan.bench)}")
    lines.append(
        f"  Free transfers used: {verdict.free_transfers_used} of "
        f"{adviser.team.free_transfers}. Points cost: {verdict.points_cost}"
    )
    if verdict.bank_after is not None:
        lines.append(f"  Bank after: {format_price(verdict.bank_after)}")
    if advice.hit_option:
        hit, net = advice.hit_option
        moves = site.moves_text(adviser, hit.transfers)
        lines += ["", f"Option with a points hit: {moves}, gains {net:.1f} after the hit"]
    watch = []
    for item in advice.watch:
        move = f"{players[item.move.out].web_name} to {players[item.move.into].web_name}"
        status = [*item.problems, *(f"wait for {text}" for text in item.waits)]
        watch.append(f"{move}: {'. '.join(status) or 'possible now'}")
    for title, items in (
        ("Problems", verdict.problems),
        ("Flags", verdict.flags),
        ("Notes", verdict.notes),
        ("Moves being watched", watch),
    ):
        if items:
            lines += ["", title, *(f"  {item}" for item in items)]
    return "\n".join([*lines, "", f"Data as of {_eastern(as_of)}"])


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
