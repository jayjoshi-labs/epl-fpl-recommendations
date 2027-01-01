"""Command line.

fpl-agent status: show deadlines, squad and flags.
fpl-agent team: show the team worked out from FPL's records.
fpl-agent transfers: list the transfers made for each gameweek.
fpl-agent check: test a plan against every rule before it is recommended.
fpl-agent projections: combine projected points and show where they fall short.
fpl-agent models: save what each model picks for the next gameweek, and score past ones.
fpl-agent recommend: this week's advice. --publish also writes the web page.
"""

import argparse
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import model_test, sample, settings, site
from .advice import Advice, Adviser
from .client import FeedError, FplClient, check_fixtures
from .compare import compared
from .inputs import (
    load_choices,
    load_comparison,
    load_moves,
    load_plan,
    load_projections,
    load_team,
    load_watchlist,
)
from .models import POSITIONS, Bootstrap, EntryHistory, Picks, Player, format_price
from .projections import ProjectionLimits, combine
from .rules import CHIPS, Limits, Plan, TeamState, Verdict, check_plan
from .team import BuiltTeam, build_team

PAGE = settings.ROOT / "docs" / "index.html"
MODEL_LOG = settings.ROOT / "model_test.json"
EASTERN = ZoneInfo("America/New_York")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fpl-agent", description="Read-only FPL adviser")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("status", "show deadlines, squad and flags"),
        ("team", "show the squad, prices, bank and free transfers"),
        ("transfers", "list the transfers made for each gameweek"),
        ("check", "check the current team and inputs/plan.yaml against every rule"),
        ("projections", "combine inputs/manual_projections.csv with FPL's own numbers"),
        ("models", "save each model's picks before the deadline and score past ones"),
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
            if args.command == "team":
                print(team_report(client, team_id, now, limits, folder))
                return 0
            if args.command == "transfers":
                print(transfers_report(client, team_id, now, limits))
                return 0
            if args.command == "models":
                log = Path("sample-model-test.json") if args.sample else MODEL_LOG
                print(models_report(client, team_id, now, limits, folder, log))
                return 0
            if args.command == "projections":
                print(projection_report(client, team_id, now, projection_limits, limits, folder))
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
                    comparison = load_comparison(
                        watchlist.with_name("comparison.yaml"), adviser.feed, advice.gameweek
                    )
                    players = []
                    for player_id, note in comparison.notes if comparison else ():
                        summary = client.player_summary(player_id)
                        summary.require_fresh(limits.max_age_hours, now)
                        players.append(compared(adviser.players[player_id], summary.data, note))
                    html = site.render(adviser, advice, as_of, args.sample, comparison, players)
                    page.write_text(html, "utf-8")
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


def read_team(
    client: FplClient,
    team_id: int | None,
    feed: Bootstrap,
    now: datetime,
    limits: Limits,
    folder: Path,
) -> tuple[BuiltTeam | None, TeamState, EntryHistory | None]:
    """The team from FPL's records if my_moves.yaml is there, or else typed in full."""
    history = None
    if team_id is not None:
        fetched = client.entry_history(team_id)
        fetched.require_fresh(limits.max_age_hours, now)
        history = fetched.data
    locked, upcoming = feed.last_locked_gameweek(now), feed.upcoming_gameweeks(now)
    moves_file = folder / "my_moves.yaml"
    if history is None or not moves_file.exists():
        return None, load_team(folder / "my_team.yaml", feed), history
    if locked is None or not upcoming:
        raise FeedError("the team can only be worked out between the first and last deadlines")

    confirmed = load_moves(moves_file, feed)
    if max(week.event for week in history.current) != locked.id:
        raise FeedError(f"FPL's history does not include GW{locked.id} yet")
    records = client.entry_transfers(team_id)
    if records.as_of <= locked.deadline_time:
        raise FeedError(f"FPL's transfer list is from before the GW{locked.id} deadline")
    # A squad is fixed once its deadline passes, so an old cached copy is still right.
    picks = client.lasting_picks(team_id, locked.id).data
    built = build_team(
        feed, picks, history, records.data, confirmed, limits.max_free_transfers, upcoming[0].id
    )
    return built, built.state, history


def team_report(
    client: FplClient, team_id: int | None, now: datetime, limits: Limits, folder: Path
) -> str:
    bootstrap = client.bootstrap()
    bootstrap.require_fresh(limits.max_age_hours, now)
    feed = bootstrap.data
    built, team, _ = read_team(client, team_id, feed, now, limits, folder)
    paid = built.paid if built else {}
    lines = [f"Team for GW{team.gameweek}", f"  {'':<24}{'Paid':>7}{'Now':>7}{'Sells':>7}"]
    for position in POSITIONS.values():
        for player in feed.elements:
            if player.id in team.selling_prices and player.position == position:
                bought = format_price(paid[player.id]) if player.id in paid else "-"
                sells = format_price(team.selling_prices[player.id])
                now_text = format_price(player.now_cost)
                name = f"{position} {player.web_name}"
                lines.append(f"  {name:<24}{bought:>7}{now_text:>7}{sells:>7}")
    lines += [f"  Bank: {format_price(team.bank)}", f"  Free transfers: {team.free_transfers}"]
    lines.append(f"  Confirmed: {_eastern(team.confirmed_at)}")
    lines += [f"  {note}" for note in (built.notes if built else ["Typed in full"])]
    return "\n".join(lines)


def transfers_report(client: FplClient, team_id: int | None, now: datetime, limits: Limits) -> str:
    if team_id is None:
        raise ValueError("Set FPL_TEAM_ID in .env or pass --team-id")
    bootstrap, history = client.bootstrap(), client.entry_history(team_id)
    for fetched in (bootstrap, history):
        fetched.require_fresh(limits.max_age_hours, now)
    records = client.entry_transfers(team_id)
    locked = bootstrap.data.last_locked_gameweek(now)
    if locked and records.as_of <= locked.deadline_time:
        raise FeedError(f"FPL's transfer list is from before the GW{locked.id} deadline")

    names = {player.id: player.web_name for player in bootstrap.data.elements}
    chips = {play.event: CHIPS.get(play.name, play.name) for play in history.data.chips}
    lines = ["Transfers by gameweek, newest first"]
    for week in sorted(history.data.current, key=lambda week: -week.event):
        made = [item for item in records.data if item.event == week.event]
        chip = f", {chips[week.event]}" if week.event in chips else ""
        cost = f", cost {week.event_transfers_cost} points" if week.event_transfers_cost else ""
        lines.append(f"GW{week.event}{chip}{cost}" + ("" if made else ": none"))
        for item in sorted(made, key=lambda item: item.time):
            out = names.get(item.element_out, f"player {item.element_out}")
            into = names.get(item.element_in, f"player {item.element_in}")
            lines.append(
                f"  {out} ({format_price(item.element_out_cost)}) to "
                f"{into} ({format_price(item.element_in_cost)})"
            )
    return "\n".join(lines)


def check_report(
    client: FplClient, team_id: int | None, now: datetime, limits: Limits, folder: Path
) -> tuple[str, bool]:
    bootstrap = client.bootstrap()
    bootstrap.require_fresh(limits.max_age_hours, now)
    feed = bootstrap.data
    built, team, history = read_team(client, team_id, feed, now, limits, folder)
    plan = load_plan(folder / "plan.yaml", feed)

    locked = feed.last_locked_gameweek(now)
    if team_id is None:
        notes = ["Squad not compared with FPL: no FPL_TEAM_ID set"]
    elif built:
        notes = built.notes
    elif locked:
        notes = _changes_since_deadline(feed, client.lasting_picks(team_id, locked.id).data, team)
    else:
        notes = []

    chips_played = history.chips if history else None
    verdict = check_plan(feed, team, plan, limits, now, chips_played)
    verdict.notes += notes
    lines = [f"Data as of {_eastern(bootstrap.as_of)}", ""]
    lines += _verdict_lines(feed, team, plan, verdict)
    return "\n".join(lines), verdict.ok


def models_report(
    client: FplClient,
    team_id: int | None,
    now: datetime,
    limits: Limits,
    folder: Path,
    path: Path,
) -> str:
    bootstrap, fixtures = client.bootstrap(), client.fixtures()
    for fetched in (bootstrap, fixtures):
        fetched.require_fresh(limits.max_age_hours, now)
    feed = bootstrap.data
    check_fixtures(feed, fixtures.data)
    log, lines = model_test.load(path), []
    try:
        # Only the list of players matters here, so an older cached team record is fine.
        _, team, _ = read_team(
            client, team_id, feed, now, replace(limits, max_age_hours=24 * 7), folder
        )
        squad = set(team.selling_prices)
    except (FeedError, ValueError) as error:
        squad = set()
        lines.append(f"No captain saved, because the team could not be read: {error}")
    oldest = min(bootstrap.as_of, fixtures.as_of)
    gameweek, entry = model_test.choose(feed, fixtures.data, squad, oldest, now)
    log[str(gameweek)] = entry
    model_test.save(path, log)

    names = {player.id: player.web_name for player in feed.elements}
    lines.append(f"Saved for GW{gameweek}, data as of {_eastern(oldest)}")
    for name, label in model_test.MODELS.items():
        pick = entry["picks"][name]
        lines.append(f"  {label}: captain {names.get(pick['captain'], 'none')}")
        lines.append(f"    Top {model_test.TOP}: {', '.join(names[i] for i in pick['top'])}")
    points = {
        int(week): {
            p.id: p.stats.total_points for p in client.gameweek_points(int(week)).data.elements
        }
        for week in log
        if model_test.finished(fixtures.data, int(week))
    }
    return "\n".join([*lines, "", model_test.report(log, points, feed)])


def projection_report(
    client: FplClient,
    team_id: int | None,
    now: datetime,
    limits: ProjectionLimits,
    rule_limits: Limits,
    folder: Path,
) -> str:
    bootstrap, fixtures = client.bootstrap(), client.fixtures()
    for fetched in (bootstrap, fixtures):
        fetched.require_fresh(limits.max_age_hours, now)
    feed = bootstrap.data
    check_fixtures(feed, fixtures.data)
    typed = load_projections(folder / "manual_projections.csv", feed)
    combined = combine(feed, fixtures.data, typed, bootstrap.as_of, limits, now)

    owned = set()
    if any((folder / name).exists() for name in ("my_team.yaml", "my_moves.yaml")):
        _, team, _ = read_team(client, team_id, feed, now, rule_limits, folder)
        owned = set(team.selling_prices)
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
    _, team, history = read_team(client, team_id, feed, now, limits, folder)
    chips = history.chips if history else None
    adviser = Adviser(feed, fixtures.data, team, combined, limits, advice_limits, now, chips)
    choices = watchlist.with_name("my_choices.yaml")
    adviser.choices = load_choices(choices, feed, adviser.next.id)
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
    lines += [f"  {note}" for note in adviser.choice_notes(plan)]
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
