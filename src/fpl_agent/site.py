"""Writes the recommendation as one self-contained web page.

The page is public. It shows the team and the advice, and never the owner's name, contact
details or FPL team ID. Projections are shown combined, not per outside source.
"""

from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from .advice import Advice, Adviser
from .models import POSITIONS, Player, format_price
from .rules import Transfer
from .shirts import BOOKING, fitness, shirt

EASTERN = ZoneInfo("America/New_York")

STYLE = """
:root{--bg:#eef2f0;--card:#fff;--ink:#14231c;--soft:#52645b;--line:#d3ddd8;--pitch:#1d6b45;
--pitch2:#1a6240;--mark:#ffffff59;--key:#c8321f;--e2:#cfe9d9;--e3:#e4e8e6;--e4:#f7d6cc;--e5:#e9a596}
@media(prefers-color-scheme:dark){:root{--bg:#0f1714;--card:#18231e;--ink:#e8efeb;--soft:#a0b1a8;
--line:#2c3a33;--pitch:#174f35;--pitch2:#154830;--mark:#ffffff38;--key:#ff8a73;--e2:#1f4a34;
--e3:#2a3630;--e4:#5a3128;--e5:#7c3426}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);line-height:1.5;
font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main,header,footer{max-width:1040px;margin:auto;padding:0 20px}
header{padding-top:28px}
.top{display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap;font-weight:600}
.top span:last-child{color:var(--soft);font-weight:400}
h1{font-size:clamp(2rem,6vw,3.5rem);line-height:1.08;letter-spacing:-.025em;margin:32px 0 12px;
text-wrap:balance}
.lead{font-size:1.125rem;max-width:62ch;margin:0 0 8px}
.soft{color:var(--soft)}
.old{display:none;border:2px solid var(--key);border-radius:8px;padding:10px 14px;margin-top:20px}
.facts{display:flex;flex-wrap:wrap;gap:12px 40px;margin:24px 0 36px;padding:0}
.facts div{min-width:110px}.facts dt{color:var(--soft);font-size:.875rem}
.facts dd{margin:0;font-weight:650;font-size:1.125rem}
h2{font-size:1.375rem;letter-spacing:-.01em;margin:44px 0 12px}
.pitch{border-radius:14px;padding:22px 10px;color:#fff;border:2px solid var(--mark);
background:repeating-linear-gradient(var(--pitch) 0 70px,var(--pitch2) 70px 140px)}
.row{display:flex;justify-content:center;gap:6px;margin-bottom:16px}
.p{flex:0 1 132px;min-width:0;text-align:center}
.shirt{display:inline-block;width:62px;position:relative}
.kit{display:block;width:100%;height:auto}
.tag{position:absolute;left:-4px;top:-2px;width:20px;height:20px}.tag+.tag{top:20px}
.mini{display:inline-block;width:24px;vertical-align:middle;margin-right:8px}
.arm{position:absolute;right:-4px;top:-3px;background:#14231c;color:#fff;border-radius:50%;
width:22px;height:22px;display:grid;place-items:center;font-size:.75rem}
.p b{display:block;font-size:clamp(.66rem,2.6vw,.95rem);line-height:1.2;margin-top:6px;
overflow-wrap:anywhere}
.p small{display:block;font-size:.8125rem}
.bench{display:flex;gap:6px;background:var(--card);border:1px solid var(--line);border-radius:14px;
padding:14px 10px;margin-top:10px;justify-content:center}
.key{display:flex;flex-wrap:wrap;gap:4px 20px}.key .tag{position:static;vertical-align:-4px}
.scroll{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:12px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:9px 12px;text-align:left;border-top:1px solid var(--line);white-space:nowrap}
thead th{border-top:0;color:var(--soft);font-weight:500;font-size:.875rem}
.watch{list-style:none;padding:0}.watch li{background:var(--card);border:1px solid var(--line);
border-radius:12px;padding:12px 16px;margin-bottom:8px}
.f{border-radius:6px;padding:2px 8px;display:inline-block;font-size:.875rem;margin:1px 0}
.d1,.d2{background:var(--e2)}.d3{background:var(--e3)}.d4{background:var(--e4)}
.d5{background:var(--e5)}
ul{padding-left:20px;margin:8px 0}
@media(max-width:600px){.wide{display:none}.shirt{width:52px}.mini{width:20px;margin-right:5px}
.pitch,.bench{padding-left:4px;padding-right:4px}
.row,.bench{gap:2px}th,td{padding:8px 6px}td:first-child .soft{display:block}
.f{padding:2px 5px;font-size:.8125rem}}
footer{color:var(--soft);font-size:.875rem;padding-top:36px;padding-bottom:44px}
a{color:inherit}
"""

SCRIPT = """
const end=new Date(document.body.dataset.deadline);
if(new Date()>end)document.querySelector('.old').style.display='block';
"""


def eastern(moment: datetime) -> str:
    local = moment.astimezone(EASTERN)
    clock = f"{local:%I:%M%p}".lstrip("0").lower()
    return f"{local:%a} {local.day} {local:%b}, {clock} ET"


def headline(adviser: Adviser, advice: Advice) -> str:
    if not advice.plan.transfers:
        return f"GW{advice.gameweek}: hold, no transfers"
    return f"GW{advice.gameweek}: {moves_text(adviser, advice.plan.transfers)}"


def moves_text(adviser: Adviser, transfers: list[Transfer]) -> str:
    names = adviser.players
    return ", ".join(f"{names[t.out].web_name} to {names[t.into].web_name}" for t in transfers)


def render(adviser: Adviser, advice: Advice, data_time: datetime, sample: bool = False) -> str:
    plan, verdict, players = advice.plan, advice.verdict, adviser.players
    gameweek = advice.gameweek
    clubs = {team.id: team.short_name for team in adviser.feed.teams}
    label = "Sample page with made-up players" if sample else "My FPL team"
    bank = verdict.bank_after if verdict.bank_after is not None else adviser.team.bank

    def fixture_text(player_id: int) -> str:
        found = adviser.matches(player_id, gameweek)
        return ", ".join(adviser.opponent(players[player_id], match) for match in found) or "blank"

    def token(player_id: int) -> str:
        player = players[player_id]
        arm = ""
        if player_id == plan.captain:
            arm = '<span class="arm" title="Captain">C</span>'
        elif player_id == plan.vice_captain:
            arm = '<span class="arm" title="Vice-captain">V</span>'
        tags = BOOKING if player_id in advice.near_ban else ""
        if player.is_flagged:
            tags += fitness(player.flag_text)
        kit = shirt(clubs[player.team], player.position == "GK")
        return (
            f'<div class="p"><span class="shirt">{kit}{tags}{arm}</span>'
            f"<b>{escape(player.web_name)}</b><small>{escape(fixture_text(player_id))}</small>"
            f"<small>{adviser.points(player_id, gameweek):.1f} pts</small></div>"
        )

    rows = "".join(
        '<div class="row">'
        + "".join(token(i) for i in plan.starting if players[i].position == position)
        + "</div>"
        for position in POSITIONS.values()
    )
    facts = [
        ("Deadline", eastern(advice.deadline)),
        ("Captain", players[plan.captain].web_name),
        ("Vice-captain", players[plan.vice_captain].web_name),
        ("Free transfers used", f"{verdict.free_transfers_used} of {adviser.team.free_transfers}"),
        ("Points cost", str(verdict.points_cost)),
        ("Bank after", format_price(bank)),
    ]
    if advice.gain is not None:
        facts.append(("Projected gain", f"{advice.gain:.1f} pts"))

    parts = [
        f"<header><div class='top'><span>{label}</span>"
        f"<span>Data from {eastern(data_time)}</span></div>",
        '<p class="old">This deadline has passed, so the advice below is out of date.</p>',
        f"<h1>{escape(headline(adviser, advice))}</h1>",
        *(f'<p class="lead">{escape(reason)}.</p>' for reason in advice.reasons),
        *(f'<p class="lead">Wait until {escape(text)} has finished.</p>' for text in advice.waits),
        f'<p class="soft">Main risk: {escape(advice.risk)}.</p>',
        '<dl class="facts">'
        + "".join(f"<div><dt>{name}</dt><dd>{escape(text)}</dd></div>" for name, text in facts)
        + "</dl></header><main>",
        f"<h2>Lineup for GW{gameweek}</h2>",
        f'<div class="pitch">{rows}</div>',
        '<div class="bench">' + "".join(token(i) for i in plan.bench) + "</div>",
        '<p class="soft">Bench in substitution order, after the keeper. '
        "Points are projections, before the captain is doubled.</p>",
        f'<p class="soft key"><span>{BOOKING} One yellow card from a ban</span>'
        f"<span>{fitness('Fitness doubt')} Fitness or availability doubt</span></p>",
    ]
    alerts = [*verdict.problems, *verdict.flags, *verdict.notes]
    if alerts:
        items = "".join(f"<li>{escape(text)}</li>" for text in alerts)
        parts.append(f"<h2>Worth knowing</h2><ul>{items}</ul>")
    if advice.hit_option:
        hit, net = advice.hit_option
        parts.append(
            f"<h2>Option with a points hit</h2><p>{escape(moves_text(adviser, hit.transfers))}. "
            f"Projected gain {net:.1f} points after the hit.</p>"
        )
    if advice.watch:
        parts.append("<h2>Moves being watched</h2>" + _watch_list(adviser, advice))
    parts.append("<h2>Next fixtures</h2>" + _fixture_table(adviser, advice, clubs))
    parts.append(f"<h2>Keepers compared, GW{gameweek}</h2>" + _keeper_table(adviser, advice, clubs))
    parts.append(
        "</main><footer><p>Unofficial and not connected to the Premier League or Fantasy Premier "
        "League. Prices, fixtures and player status come from the public FPL feed. "
        "Projections are estimates, not promises.</p></footer>"
    )
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(headline(adviser, advice))}</title>"
        f"<style>{STYLE}</style></head>"
        f'<body data-deadline="{advice.deadline:%Y-%m-%dT%H:%M:%SZ}">'
        + "\n".join(parts)
        + f"<script>{SCRIPT}</script></body></html>\n"
    )


def _table(head: list[str], rows: list[str]) -> str:
    titles = "".join(
        f'<th scope="col"{" class=wide" if title == "Pos" else ""}>{title}</th>' for title in head
    )
    return (
        f'<div class="scroll"><table><thead><tr>{titles}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _watch_list(adviser: Adviser, advice: Advice) -> str:
    rows = []
    for item in advice.watch:
        move = moves_text(adviser, [Transfer(item.move.out, item.move.into)])
        status = [*item.problems, *(f"Wait for {text}" for text in item.waits)]
        change = ""
        if item.next_points_change is not None:
            change = (
                f" Projected GW{advice.gameweek} change: {item.next_points_change:+.1f} points."
            )
        rows.append(
            f"<li><b>{escape(move)}</b>, {escape(item.move.when)}. "
            f"Only if {escape(item.move.only_if)}.{change}"
            f'<br><span class="soft">{escape(". ".join(status) or "Possible now")}.</span></li>'
        )
    return f'<p class="soft">Ideas, not recommendations.</p><ul class="watch">{"".join(rows)}</ul>'


def _fixture_table(adviser: Adviser, advice: Advice, clubs: dict[int, str]) -> str:
    weeks = adviser.projections.gameweeks
    ids = [*advice.plan.starting, *advice.plan.bench]
    order = list(POSITIONS.values())
    ids.sort(key=lambda item: order.index(adviser.players[item].position))
    rows = []
    for player_id in ids:
        player = adviser.players[player_id]
        cells = ""
        for week in weeks:
            chips = "<br>".join(
                f'<span class="f d{_difficulty(player.team, match)}">'
                f"{escape(adviser.opponent(player, match))}</span>"
                for match in adviser.matches(player_id, week)
            )
            cells += f"<td>{chips or 'blank'}</td>"
        rows.append(
            f"<tr><td>{_mini(player, clubs)}<b>{escape(player.web_name)}</b> "
            f'<span class="soft">{escape(clubs[player.team])}</span></td>'
            f'<td class="wide">{player.position}</td>'
            f'<td class="wide">{format_price(player.now_cost)}</td>{cells}</tr>'
        )
    head = ["Player", "Pos", "Price", *(f"GW{week}" for week in weeks)]
    table = _table(head, rows).replace(
        '<th scope="col">Price', '<th scope="col" class="wide">Price'
    )
    return table + (
        '<p class="soft">Colours show FPL\'s difficulty rating: '
        '<span class="f d2">easier</span> <span class="f d3">average</span> '
        '<span class="f d4">harder</span> <span class="f d5">hardest</span></p>'
    )


def _mini(player: Player, clubs: dict[int, str]) -> str:
    kit = shirt(clubs[player.team], player.position == "GK", label=False)
    return f'<span class="mini">{kit}</span>'


def _difficulty(team: int, match) -> int:
    return match.team_h_difficulty if match.team_h == team else match.team_a_difficulty


def _keeper_table(adviser: Adviser, advice: Advice, clubs: dict[int, str]) -> str:
    owned = {*advice.plan.starting, *advice.plan.bench}
    rows = [
        f"<tr><td>{_mini(adviser.players[i], clubs)}<b>{escape(adviser.players[i].web_name)}</b> "
        f'<span class="soft">{escape(clubs[adviser.players[i].team])}</span></td>'
        f"<td>{format_price(adviser.players[i].now_cost)}</td>"
        f"<td>{adviser.points(i, advice.gameweek):.1f}</td>"
        f"<td>{'Yes' if i in owned else ''}</td></tr>"
        for i in advice.keepers
    ]
    return _table(["Keeper", "Price", "Projected points", "In my team"], rows)
