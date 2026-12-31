"""Writes the recommendation as one self-contained web page.

The page is public. It shows the team and the advice, and never the owner's name, contact
details or FPL team ID. Projections are shown combined, not per outside source.
"""

from collections.abc import Sequence
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from .advice import Advice, Adviser
from .compare import RECENT, Compared, Comparison
from .models import POSITIONS, format_price
from .projections import FPL_SOURCE
from .rules import Transfer
from .scene import PITCH, STADIUM
from .shirts import BOOKING, CLUBS, DEFS, GLOVE, UNKNOWN, fitness, shirt

EASTERN = ZoneInfo("America/New_York")

STYLE = """
@font-face{font-family:"Barlow Condensed";font-weight:800;font-display:swap;
src:url(fonts/barlow-condensed-latin-ext-800-normal.woff2) format("woff2");
unicode-range:U+100-2BA,U+1E00-1E9F,U+1EF2-1EFF}
@font-face{font-family:"Barlow Condensed";font-weight:800;font-display:swap;
src:url(fonts/barlow-condensed-latin-800-normal.woff2) format("woff2");
unicode-range:U+0-FF,U+131,U+152-153,U+2000-206F,U+20AC,U+2122}
@font-face{font-family:"Barlow";font-weight:400;font-display:swap;
src:url(fonts/barlow-latin-ext-400-normal.woff2) format("woff2");
unicode-range:U+100-2BA,U+1E00-1E9F,U+1EF2-1EFF}
@font-face{font-family:"Barlow";font-weight:400;font-display:swap;
src:url(fonts/barlow-latin-400-normal.woff2) format("woff2");
unicode-range:U+0-FF,U+131,U+152-153,U+2000-206F,U+20AC,U+2122}
@font-face{font-family:"Barlow";font-weight:600;font-display:swap;
src:url(fonts/barlow-latin-ext-600-normal.woff2) format("woff2");
unicode-range:U+100-2BA,U+1E00-1E9F,U+1EF2-1EFF}
@font-face{font-family:"Barlow";font-weight:600;font-display:swap;
src:url(fonts/barlow-latin-600-normal.woff2) format("woff2");
unicode-range:U+0-FF,U+131,U+152-153,U+2000-206F,U+20AC,U+2122}
*{box-sizing:border-box;min-width:0}
html{scroll-behavior:smooth;scroll-padding-top:64px}
body{margin:0;color-scheme:light;background:#fff;color:#10212b;line-height:1.5;overflow-x:clip;
font:400 1.0625rem/1.5 Barlow,system-ui,sans-serif}
h1,h2,h3,.big{font-family:"Barlow Condensed","Arial Narrow",Impact,sans-serif;font-weight:800;
line-height:1;margin:0;text-wrap:balance}
b{font-weight:600}
nav{position:sticky;top:0;z-index:5;background:#07263d;color:#fff;display:flex;gap:22px;
align-items:center;padding:0 max(4vw,16px);overflow-x:auto}
nav b{flex:1 0 auto;padding:14px 0}nav a{color:#fff;text-decoration:none;padding:14px 0;flex:none}
nav a:hover{color:#ffd23f}
.hero{position:relative;min-height:min(calc(100svh - 54px),860px);background:#07263d;color:#fff;
text-align:center;padding:clamp(32px,7vh,76px) 16px 330px}
.scene{position:absolute;inset:0;width:100%;height:100%}
.hero>div{position:relative}
.hero h1{font-size:clamp(3.2rem,10vw,7rem);max-width:12ch;margin:auto}
.hero p{max-width:44ch;margin:14px auto 0;font-size:1.1875rem;text-wrap:balance}
.clock{display:flex;justify-content:center;gap:10px;margin-top:22px}
.clock span{background:#07263dd9;border-radius:12px;padding:8px 6px;width:76px;font-size:.875rem}
.clock b{display:block;font:800 2.25rem/1 "Barlow Condensed",Impact,sans-serif}
.hero .due{background:#07263dd9;border-radius:12px;padding:6px 16px;width:fit-content}
.clock:empty{display:none}
.old{display:none;background:#e8432e;border-radius:12px;padding:10px 16px;width:fit-content}
.captain{position:relative;text-align:center;padding:0 16px 56px}
.disc{width:210px;height:210px;margin:-120px auto 20px;border-radius:50%;border:8px solid #fff;
display:grid;place-items:center;position:relative;box-shadow:0 14px 34px #07263d55;
background:linear-gradient(#ffd23f,#ff8a3d)}
.disc .kit{width:122px}
.captain h2{font-size:clamp(2.4rem,6vw,3.75rem)}
.captain p{max-width:56ch;margin:12px auto 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;
max-width:980px;margin:32px auto 0}
.tiles div{border-radius:18px;padding:20px 12px;color:#fff;background:#0f5472}
.tiles div:nth-child(2){background:#c9371f}.tiles div:nth-child(3){background:#14783a}
.tiles div:nth-child(4){background:#ffd23f;color:#10212b}
.tiles .big{font-size:2.6rem;display:block}
section{padding:clamp(48px,7vw,84px) max(4vw,16px)}
section>*{max-width:1080px;margin-inline:auto}
section h2{font-size:clamp(2.2rem,5vw,3.4rem);margin-bottom:8px}
.team{position:relative;color:#fff;overflow:hidden;
background:repeating-linear-gradient(#23984d 0 96px,#1d8a44 96px 192px)}
.team>*{position:relative}.team>.lines{position:absolute;inset:210px 0 auto;height:760px;width:100%;
max-width:none}
.row{display:flex;justify-content:center;gap:8px;margin-bottom:22px}
.pitch{padding-top:44px}
.p{flex:0 1 140px;text-align:center;background:none;border:0;color:inherit;font:inherit;
padding:4px 0;cursor:pointer;border-radius:14px}
.shirt{display:inline-block;width:86px;position:relative;transition:transform .2s}
.p:hover .shirt{transform:translateY(-8px) rotate(-3deg)}
.p:focus-visible,nav a:focus-visible{outline:3px solid #ffd23f;outline-offset:2px}
.kit{display:block;width:100%;height:auto}
.tag{position:absolute;left:-7px;top:-3px;width:26px;height:26px}.tag+.tag{top:25px}
.arm{position:absolute;right:-7px;top:-5px;background:#ffd23f;color:#10212b;border-radius:50%;
width:30px;height:30px;display:grid;place-items:center;font-weight:600}
.plate{display:block;border-radius:12px;overflow:hidden;color:#10212b;margin-top:2px;
box-shadow:0 5px 12px #04200f55}
.plate>*{display:block;padding:3px 4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.plate strong{font:800 clamp(.95rem,3.4vw,1.35rem)/1.2 "Barlow Condensed",Impact,sans-serif;
background:#07263d;color:#fff}
.plate b{background:#fff;font-size:1.125rem;line-height:1.3}
.plate small{font-size:.875rem;font-weight:600;line-height:1.35}
.kit text{font-family:"Barlow Condensed",Impact,sans-serif}
.mini text,.bar text{display:none}
.bench{display:flex;justify-content:center;gap:8px;background:#0b4a26;border-radius:22px;
padding:18px 8px;margin-top:8px}
.bench .shirt{width:66px}
.key{display:flex;flex-wrap:wrap;gap:6px 22px;justify-content:center;margin-top:18px}
.key .tag{position:static;width:22px;height:22px;vertical-align:-5px}
.notes{list-style:none;padding:0;text-align:center;font-weight:600}
.card{border:0;border-radius:22px;padding:24px;width:min(400px,92vw);color:#10212b;
box-shadow:0 20px 60px #0008;text-align:left}
.team>.card{position:fixed;inset:0;margin:auto;height:fit-content;max-height:90vh;overflow:auto}
.card::backdrop{background:#07263dbf}
.card h3{font-size:2.3rem}.card p{margin:6px 0 14px}
.card dl{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:0 0 16px}
.card dt{font-size:.9375rem;color:#48606e}.card dd{margin:0;font-weight:600;font-size:1.25rem}
.card button{margin-top:18px;min-height:44px;width:100%;border:0;border-radius:12px;font:inherit;
font-weight:600;background:#07263d;color:#fff;cursor:pointer}
.points{background:#07263d;color:#fff}
.bar{display:grid;grid-template-columns:34px minmax(96px,150px) 1fr;gap:12px;align-items:center;
margin-top:10px}
.bar i{display:block;height:30px;border-radius:0 8px 8px 0;border:1px solid #fff8;position:relative}
.bar div{display:flex;align-items:center;gap:10px;font-weight:600}
.bar .x2{border-style:dashed;margin-left:-10px;opacity:.6}
.moves{background:#ff9a4d}
.watch{list-style:none;padding:0;display:grid;gap:18px;margin-top:22px;
grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr))}
.watch li{background:#fff;border-radius:22px;padding:22px;box-shadow:0 10px 24px #8a3d0a40}
.swap{display:flex;align-items:center;justify-content:center;gap:14px;text-align:center}
.swap div{flex:1}.swap .kit{width:86px;margin:auto}.swap svg.go{width:44px;flex:none}
.swap strong{font:800 1.45rem/1 "Barlow Condensed",Impact,sans-serif}
.watch .big{font-size:2.6rem;color:#14783a}.watch .down{color:#c9371f}
.watch p{margin:12px 0 0}.now{border-top:2px solid #ffd9bd;padding-top:12px}
.compare{background:#0f5472;color:#fff}.compare>p{max-width:1080px;font-size:1.1875rem}
.versus{list-style:none;padding:0;display:grid;gap:18px;margin-top:26px;
grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr))}
.versus li{background:#fff;color:#10212b;border-radius:22px;padding:22px}
.versus .kit{width:92px;margin:auto}.versus h3{font-size:2rem;text-align:center;margin-top:6px}
.versus h3+p{text-align:center;margin:4px 0 14px}
.rate{display:flex;flex-wrap:wrap;align-items:center;gap:0 10px;margin:8px 0}
.rate span{flex:0 0 100%;font-size:.9375rem}.rate i{height:22px;background:#c9371f;
border-radius:0 7px 7px 0}.rate+.rate i{background:#0f5472}
.versus dl{display:grid;grid-template-columns:1fr auto;gap:6px 12px;margin:16px 0}
.versus dd{margin:0;font-weight:600;text-align:right}
.run{display:grid;grid-template-columns:repeat(5,1fr);gap:4px;text-align:center;
font-size:.875rem}.run .f{padding:6px 0;font-size:.75rem}
table{border-collapse:collapse;width:100%;margin-top:18px}
th{text-align:left;font-weight:600;padding:8px 6px}
td{padding:7px 6px;border-top:1px solid #d9e1e5}
.mini{display:inline-block;width:32px;vertical-align:middle;margin-right:10px}
.f{border-radius:10px;padding:6px 8px;display:block;text-align:center;font-weight:600;
font-size:.9375rem;white-space:nowrap}.f+.f{margin-top:4px}
.d1,.d2{background:#45c074}.d3{background:#e6ebee}.d4{background:#ffae7a}
.d5{background:#c9371f;color:#fff}
.legend{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.keepers{background:#ffd23f}.keepers .bar i{background:#07263d;border:0}
.keepers .other i{background:#07263d66}
footer{background:#07263d;color:#fff;padding:32px max(4vw,16px) 44px;font-size:.9375rem}
footer p{max-width:70ch;margin:auto;text-align:center}
@keyframes drop{from{transform:translateY(-26px)}}
.pitch .shirt{animation:drop .5s cubic-bezier(.3,1.6,.5,1)}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}
html{scroll-behavior:auto}}
@media(max-width:640px){.hero{padding-bottom:300px}.shirt{width:62px}.bench .shirt{width:56px}
.row,.bench{gap:5px}.plate small{font-size:.8125rem;padding:3px 0}
.plate strong{font-size:.9rem;padding:4px 1px}.tag{width:21px;height:21px;left:-5px}
.tag+.tag{top:20px}.arm{width:24px;height:24px;font-size:.875rem}.clock span{width:68px}
.tiles{grid-template-columns:1fr 1fr}
table,tbody,thead{display:block}tr{display:grid;grid-template-columns:repeat(5,1fr);gap:4px;
padding:8px 0;border-top:1px solid #d9e1e5}td,th{border:0;padding:0}td:first-child{grid-column:1/-1}
th:first-child{display:none}thead tr{border:0;text-align:center}th{text-align:center}
.f{padding:6px 2px;font-size:.8125rem}}
"""

SCRIPT = """
{const end=new Date(document.body.dataset.deadline),box=document.querySelector('.clock');
const tick=()=>{const left=end-new Date();
if(left<=0){document.querySelector('.old').style.display='block';box.textContent='';return}
const m=Math.floor(left/60000);
box.innerHTML=[[Math.floor(m/1440),'days'],[Math.floor(m/60)%24,'hours'],[m%60,'minutes']]
.map(([n,t])=>`<span><b>${n}</b>${t}</span>`).join('');setTimeout(tick,15000)};tick()}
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


def form_only(adviser: Adviser, advice: Advice) -> bool:
    """True if FPL is the only source. Its projection is recent form, cut for injury doubt."""
    ids = [*advice.plan.starting, *advice.plan.bench]
    weeks = [adviser.projections.players[item][advice.gameweek] for item in ids]
    return all(set(week.by_source) <= {FPL_SOURCE} for week in weeks)


def render(
    adviser: Adviser,
    advice: Advice,
    data_time: datetime,
    sample: bool = False,
    comparison: Comparison | None = None,
    compared: Sequence[Compared] = (),
) -> str:
    plan, verdict, players = advice.plan, advice.verdict, adviser.players
    gameweek = advice.gameweek
    clubs = {team.id: team.short_name for team in adviser.feed.teams}
    label = "Sample page, made-up players" if sample else "My FPL team"
    bank = verdict.bank_after if verdict.bank_after is not None else adviser.team.bank
    captain = players[plan.captain]
    scores = {item: adviser.points(item, gameweek) for item in [*plan.starting, *plan.bench]}
    total = sum(scores[item] for item in plan.starting) + scores[plan.captain]
    title = moves_text(adviser, plan.transfers) if plan.transfers else f"Hold in GW{gameweek}"

    def token(player_id: int) -> str:
        player = players[player_id]
        arm = ""
        found = adviser.matches(player_id, gameweek)
        colour = f"d{_difficulty(player.team, found[0])}" if len(found) == 1 else "d3"
        if player_id == plan.captain:
            arm = '<span class="arm" title="Captain">C</span>'
        elif player_id == plan.vice_captain:
            arm = '<span class="arm" title="Vice-captain">V</span>'
        tags = GLOVE if player.position == "GK" else ""
        tags += BOOKING if player_id in advice.near_ban else ""
        tags += fitness(player.flag_text) if player.is_flagged else ""
        return (
            f'<button class="p" popovertarget="p{player_id}">'
            f'<span class="shirt">{shirt(clubs[player.team])}{tags}{arm}</span>'
            f'<span class="plate"><strong>{escape(player.web_name)}</strong>'
            f"<b>{scores[player_id]:.1f}</b>"
            f'<small class="{colour}">{escape(_fixture_text(adviser, player_id, gameweek))}</small>'
            "</span></button>"
        )

    rows = "".join(
        '<div class="row">'
        + "".join(token(i) for i in plan.starting if players[i].position == position)
        + "</div>"
        for position in POSITIONS.values()
    )
    tiles = [
        (f"{total:.0f}", "projected points, captain doubled"),
        (f"{verdict.free_transfers_used} of {adviser.team.free_transfers}", "free transfers used"),
        (format_price(bank), "left in the bank"),
        (str(verdict.points_cost), "points spent on hits"),
    ]
    if advice.gain:
        tiles[3] = (f"+{advice.gain:.1f}", "points gained over holding")

    chosen = ""
    if adviser.config.opponent_weight and form_only(adviser, advice):
        ranked = sorted(plan.starting, key=lambda item: -adviser.captain_score(item))[:4]
        listed = ", ".join(
            f"{escape(players[item].web_name)} {adviser.captain_score(item):.1f}" for item in ranked
        )
        chosen = f"<p>Captain scores with the opponent counted: {listed}.</p>"

    if note := adviser.captain_note(plan):
        chosen += f"<p>{escape(note)}.</p>"

    parts = [
        f"{DEFS}<nav><b>{label}</b>"
        + "".join(
            f'<a href="#{name.lower()}">{name}</a>'
            for name in ("Team", "Points", "Moves", "Compare", "Fixtures", "Keepers")
            if (name != "Moves" or advice.watch) and (name != "Compare" or comparison)
        )
        + "</nav>",
        f'<header class="hero">{STADIUM}<div>'
        '<p class="old">This deadline has passed, so this advice is out of date.</p>'
        f"<h1>{escape(title)}</h1>",
        *(f"<p>{escape(reason)}.</p>" for reason in advice.reasons),
        *(f"<p>Wait until {escape(text)} has finished.</p>" for text in advice.waits),
        f'<div class="clock"></div><p class="due">Deadline {eastern(advice.deadline)}</p>'
        "</div></header>",
        f'<div class="captain"><div class="disc">{shirt(clubs[captain.team])}</div>'
        f"<h2>{escape(captain.web_name)} is captain</h2>"
        f"<p>{escape(_fixture_text(adviser, plan.captain, gameweek))}, projected for "
        f"{scores[plan.captain]:.1f} points before doubling. "
        f"{escape(players[plan.vice_captain].web_name)} is vice-captain.</p>{chosen}"
        f"<p>Main risk: {escape(advice.risk[:1].lower() + advice.risk[1:])}.</p>"
        '<div class="tiles">'
        + "".join(f'<div><span class="big">{big}</span>{text}</div>' for big, text in tiles)
        + "</div></div><main>",
        f'<section class="team" id="team">{PITCH}<h2>The team for GW{gameweek}</h2>'
        "<p>Projected points, then the match, coloured by FPL difficulty. "
        "Tap a player for more.</p>"
        f'<div class="pitch">{rows}</div>'
        '<div class="bench">' + "".join(token(i) for i in plan.bench) + "</div>"
        '<p class="key"><span>Bench in substitution order, after the keeper</span>'
        f"<span>{GLOVE} Goalkeeper</span><span>{BOOKING} One yellow card from a ban</span>"
        f"<span>{fitness('Fitness doubt')} Fitness or availability doubt</span></p>",
    ]
    alerts = [*verdict.problems, *verdict.flags, *verdict.notes]
    if alerts:
        items = "".join(f"<li>{escape(text)}</li>" for text in alerts)
        parts.append(f'<ul class="notes">{items}</ul>')
    if advice.hit_option:
        hit, net = advice.hit_option
        parts.append(
            f"<p>Option with a points hit: {escape(moves_text(adviser, hit.transfers))}. "
            f"Projected gain {net:.1f} points after the hit.</p>"
        )
    parts += [_card(adviser, item, clubs) for item in scores]
    parts.append("</section>" + _points_chart(adviser, advice, clubs, scores))
    if advice.watch:
        parts.append(_watch_list(adviser, advice, clubs))
    if comparison:
        parts.append(_comparison(adviser, comparison, compared, clubs))
    parts += [_fixture_table(adviser, advice, clubs), _keeper_chart(adviser, advice, clubs)]
    parts.append(
        f"</main><footer><p>Data from {eastern(data_time)}. Unofficial and not connected to the "
        "Premier League or Fantasy Premier League. Prices, fixtures and player status come from "
        "the public FPL feed. Projections are estimates, not promises.</p></footer>"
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


def _fixture_text(adviser: Adviser, player_id: int, gameweek: int) -> str:
    player = adviser.players[player_id]
    found = adviser.matches(player_id, gameweek)
    return ", ".join(adviser.opponent(player, match) for match in found) or "No match"


def _chips(adviser: Adviser, player_id: int, week: int) -> str:
    player = adviser.players[player_id]
    return (
        "".join(
            f'<span class="f d{_difficulty(player.team, match)}">'
            f"{escape(adviser.opponent(player, match))}</span>"
            for match in adviser.matches(player_id, week)
        )
        or '<span class="f">none</span>'
    )


def _card(adviser: Adviser, player_id: int, clubs: dict[int, str]) -> str:
    """The panel that opens when a player is tapped. It needs no script."""
    player = adviser.players[player_id]
    facts = [
        ("Price", format_price(player.now_cost)),
        ("Form", f"{player.form:.1f}"),
        ("Owned by", f"{player.selected_by_percent:.1f}%"),
        ("Minutes", f"{player.minutes:,}"),
        ("Yellow cards", str(player.yellow_cards)),
        ("Expected goals", f"{player.expected_goals:.1f}"),
    ]
    details = "".join(f"<div><dt>{name}</dt><dd>{value}</dd></div>" for name, value in facts)
    weeks = "".join(
        f"<div><dt>GW{week}</dt><dd>{_chips(adviser, player_id, week)}</dd></div>"
        for week in adviser.projections.gameweeks
    )
    status = player.flag_text or "Available, no injury or ban flag"
    return (
        f'<div class="card" popover id="p{player_id}"><h3>{escape(player.web_name)}</h3>'
        f"<p>{escape(clubs[player.team])}, {player.position}. {escape(status)}.</p>"
        f"<dl>{details}</dl><dl>{weeks}</dl>"
        f'<button popovertarget="p{player_id}" popovertargetaction="hide">Close</button></div>'
    )


def _points_chart(
    adviser: Adviser, advice: Advice, clubs: dict[int, str], scores: dict[int, float]
) -> str:
    plan = advice.plan
    ranked = sorted(plan.starting, key=lambda item: -scores[item] * (1 + (item == plan.captain)))
    longest = max(1.0, *(scores[item] * (1 + (item == plan.captain)) for item in ranked))
    bars = ""
    for player_id in ranked:
        player, points = adviser.players[player_id], scores[player_id]
        colour = CLUBS.get(clubs[player.team], UNKNOWN)[0]
        bar = f'<i style="width:{84 * points / longest:.1f}%;background:{colour}"></i>'
        text = f"{points:.1f}"
        if player_id == plan.captain:
            bar += bar.replace("<i ", '<i class="x2" ')
            text = f"{points * 2:.1f}"
        bars += (
            f'<div class="bar">{shirt(clubs[player.team])}'
            f"<span>{escape(player.web_name)}</span><div>{bar}{text}</div></div>"
        )
    warning = (
        " These come from FPL alone and follow recent form. They ignore the opponent, so treat "
        "them as a rough guide."
        if form_only(adviser, advice)
        else ""
    )
    return (
        '<section class="points" id="points"><h2>Where the points should come from</h2>'
        f"<p>Projected points for GW{advice.gameweek}. The captain counts twice.{warning}</p>"
        f"{bars}</section>"
    )


def _watch_list(adviser: Adviser, advice: Advice, clubs: dict[int, str]) -> str:
    rows = []
    arrow = (
        '<svg class="go" viewBox="0 0 44 30" role="img"><title>to</title><path d="M2 15h36M26 3l13 '
        '12-13 12" fill="none" stroke="#10212b" stroke-width="5"/></svg>'
    )

    def side(player_id: int) -> str:
        player = adviser.players[player_id]
        return f"<div>{shirt(clubs[player.team])}<strong>{escape(player.web_name)}</strong></div>"

    basis = ", on recent form only" if form_only(adviser, advice) else ""
    for item in advice.watch:
        status = [*item.problems, *(f"Wait for {text}" for text in item.waits)]
        change = ""
        if item.next_points_change is not None:
            down = " down" if item.next_points_change < 0 else ""
            change = (
                f'<p><span class="big{down}">{item.next_points_change:+.1f}</span> '
                f"projected points in GW{advice.gameweek}{basis}</p>"
            )
        rows.append(
            f'<li><div class="swap">{side(item.move.out)}{arrow}{side(item.move.into)}</div>'
            f"{change}<p><b>{escape(item.move.when)}</b>, only if {escape(item.move.only_if)}.</p>"
            f'<p class="now">{escape(". ".join(status) or "Possible now")}.</p></li>'
        )
    return (
        '<section class="moves" id="moves"><h2>Moves being watched</h2>'
        f'<p>Ideas, not recommendations.</p><ul class="watch">{"".join(rows)}</ul></section>'
    )


def _comparison(
    adviser: Adviser, comparison: Comparison, compared: Sequence[Compared], clubs: dict[int, str]
) -> str:
    owned = adviser.team.selling_prices
    longest = max(0.01, *(max(item.season_rate, item.recent_rate) for item in compared))
    cards = ""
    for item in compared:
        player = item.player
        mine = ", in my team" if player.id in owned else ""
        bars = "".join(
            f'<p class="rate"><span>{name}</span><i style="width:{70 * value / longest:.0f}%"></i>'
            f"<b>{value:.2f}</b></p>"
            for name, value in (
                (f"Last {RECENT} matches", item.recent_rate),
                ("Season", item.season_rate),
            )
        )
        facts = [
            ("Points", player.total_points),
            ("Goals, assists", f"{player.goals_scored}, {player.assists}"),
            ("Expected goals", f"{player.expected_goals:.1f}"),
            ("Takes penalties", "Yes" if player.penalties_order == 1 else "Not first"),
            ("Owned by", f"{player.selected_by_percent:.1f}%"),
        ]
        weeks = "".join(
            f"<div>GW{week}{_chips(adviser, player.id, week)}</div>"
            for week in adviser.projections.gameweeks
        )
        cards += (
            f"<li>{shirt(clubs[player.team])}<h3>{escape(player.web_name)}</h3>"
            f"<p>{format_price(player.now_cost)}{mine}</p>{bars}<dl>"
            + "".join(f"<dt>{name}</dt><dd>{value}</dd>" for name, value in facts)
            + f'</dl><div class="run">{weeks}</div><p>{escape(item.note)}</p></li>'
        )
    return (
        f'<section class="compare" id="compare"><h2>{escape(comparison.title)}</h2>'
        f"<p>{escape(comparison.verdict)}</p>"
        "<p>Bars show expected goals plus assists for every 90 minutes played.</p>"
        f'<ul class="versus">{cards}</ul></section>'
    )


def _fixture_table(adviser: Adviser, advice: Advice, clubs: dict[int, str]) -> str:
    weeks = adviser.projections.gameweeks
    order = list(POSITIONS.values())
    ids = sorted(
        [*advice.plan.starting, *advice.plan.bench],
        key=lambda item: order.index(adviser.players[item].position),
    )
    rows = "".join(
        f'<tr><td><span class="mini">{shirt(clubs[adviser.players[i].team])}</span>'
        f"<b>{escape(adviser.players[i].web_name)}</b></td>"
        + "".join(f"<td>{_chips(adviser, i, week)}</td>" for week in weeks)
        + "</tr>"
        for i in ids
    )
    head = "".join(
        f'<th scope="col">{name}</th>' for name in ["Player", *(f"GW{w}" for w in weeks)]
    )
    return (
        f'<section id="fixtures"><h2>The next {len(weeks)} matches</h2><div class="legend">'
        '<span>FPL difficulty:</span><span class="f d2">easier</span><span class="f d3">average'
        '</span><span class="f d4">harder</span><span class="f d5">hardest</span></div>'
        f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></section>"
    )


def _difficulty(team: int, match) -> int:
    return match.team_h_difficulty if match.team_h == team else match.team_a_difficulty


def _keeper_chart(adviser: Adviser, advice: Advice, clubs: dict[int, str]) -> str:
    owned = {*advice.plan.starting, *advice.plan.bench}
    points = {item: adviser.points(item, advice.gameweek) for item in advice.keepers}
    longest = max(1.0, *points.values())
    bars = "".join(
        f'<div class="bar{"" if i in owned else " other"}">'
        f"{shirt(clubs[adviser.players[i].team])}"
        f"<span>{escape(adviser.players[i].web_name)}</span>"
        f'<div><i style="width:{60 * points[i] / longest:.1f}%"></i>{points[i]:.1f}'
        f"{', in my team' if i in owned else ''}</div></div>"
        for i in advice.keepers
    )
    return (
        '<section class="keepers" id="keepers"><h2>Keepers compared</h2>'
        f"<p>The best projections for GW{advice.gameweek}, next to the two I own.</p>"
        f"{bars}</section>"
    )
