"""Keeps what recent form and the match model each picked before a deadline, then scores them.

Picks are saved by player only, never with the projections behind them. A gameweek can be saved
again until its deadline, and never after it, so neither model can be helped by hindsight.
"""

import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path

from .advice import is_out
from .matchup import Matchups
from .models import Bootstrap, Fixture

MODELS = {"form": "Recent form", "match": "Match model"}
TOP = 10


def load(path: Path) -> dict[str, dict]:
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def save(path: Path, log: dict[str, dict]) -> None:
    path.write_text(json.dumps(log, indent=1) + "\n", "utf-8")


def choose(
    feed: Bootstrap,
    fixtures: Sequence[Fixture],
    squad: Iterable[int],
    as_of: datetime,
    now: datetime,
) -> tuple[int, dict]:
    """Each model's captain from the squad and its best players in the league."""
    upcoming = feed.upcoming_gameweeks(now)
    if not upcoming or not any(
        event.is_next and event.id == upcoming[0].id for event in feed.events
    ):
        raise ValueError("the feed has not moved to the next gameweek, so nothing was saved")
    gameweek = upcoming[0].id
    matchups = Matchups(fixtures)
    scores: dict[str, dict[int, float]] = {name: {} for name in MODELS}
    for player in feed.elements:
        points = matchups.points(player, gameweek)
        # Both models choose from the same players, or the test would not be fair.
        if points is None or player.ep_next is None or is_out(player):
            continue
        chance = player.chance_of_playing_next_round
        if chance is None:
            chance = 50 if player.status == "d" else 100
        scores["form"][player.id] = player.ep_next * chance / 100
        scores["match"][player.id] = points * chance / 100

    if not scores["match"]:
        raise ValueError("too little data to compare the models, so nothing was saved")

    owned = set(squad)
    picks = {}
    for name, values in scores.items():
        ranked = sorted(values, key=lambda item: (-values[item], item))
        mine = [item for item in ranked if item in owned]
        picks[name] = {"captain": mine[0] if mine else None, "top": ranked[:TOP]}
    return gameweek, {"saved_at": as_of.isoformat(timespec="seconds"), "picks": picks}


def finished(fixtures: Sequence[Fixture], gameweek: int) -> bool:
    matches = [match for match in fixtures if match.event == gameweek]
    return bool(matches) and all(match.finished for match in matches)


def report(log: dict[str, dict], points: dict[int, dict[int, int]], feed: Bootstrap) -> str:
    """Compare the models over the gameweeks that have points."""
    names = {player.id: player.web_name for player in feed.elements}
    waiting = [f"GW{week}" for week in log if int(week) not in points]
    lines, captains, tops = [], {name: [] for name in MODELS}, {name: [] for name in MODELS}
    for week, entry in log.items():
        if int(week) not in points:
            continue
        scored = points[int(week)]
        cells = []
        both = all(entry["picks"][name]["captain"] is not None for name in MODELS)
        for name, label in MODELS.items():
            pick = entry["picks"][name]
            average = sum(scored.get(item, 0) for item in pick["top"]) / max(1, len(pick["top"]))
            tops[name].append(average)
            text = f"{label}: top {TOP} averaged {average:.1f}"
            if both:
                captain = pick["captain"]
                captains[name].append(scored.get(captain, 0))
                text += f", captain {names.get(captain, captain)} {scored.get(captain, 0)}"
            cells.append(text)
        lines.append(f"  GW{week}  " + " | ".join(cells))
    if lines:
        lines.insert(0, "Points scored, captain not doubled")
        lines += ["", f"Average over {len(tops['form'])} gameweeks"]
        for name, label in MODELS.items():
            text = f"  {label}: top {TOP} {sum(tops[name]) / len(tops[name]):.2f}"
            if captains[name]:
                text += f", captain {sum(captains[name]) / len(captains[name]):.2f}"
            lines.append(text)
    if waiting:
        lines.append(f"Not finished yet: {', '.join(waiting)}")
    return "\n".join(lines) or "Nothing saved yet"
