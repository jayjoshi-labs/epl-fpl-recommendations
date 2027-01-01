"""Writes the made-up feed in this folder. Rerun after changing it: python samples/make_samples.py

Clubs, players, prices and dates are all invented. Only the field names copy the real feed.
GW18 is a Free Hit, GW19 is next, and the sample clock is 2 Jan 2030, 12:00 UTC.
"""

import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

FOLDER = Path(__file__).parent
CLUBS = 20
GAMEWEEKS = 38
GW18_DEADLINE = datetime(2029, 12, 28, 17, 30, tzinfo=UTC)
SQUAD_SHAPE = [1] * 2 + [2] * 5 + [3] * 5 + [4] * 3  # element_type of each player in a club


def utc(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def deadline(gameweek):
    return GW18_DEADLINE + timedelta(days=7 * (gameweek - 18))


def make_player(player_id, club, element_type):
    return {
        "id": player_id,
        "web_name": f"Player{player_id:03}",
        "first_name": "Sample",
        "second_name": f"Player{player_id:03}",
        "team": club,
        "element_type": element_type,
        "now_cost": 40 + player_id % 45,
        "cost_change_start": 0,
        "status": "a",
        "news": "",
        "chance_of_playing_next_round": None,
        "form": f"{player_id % 8}.5",
        "ep_next": f"{player_id % 7}.0",
        "total_points": player_id % 90,
        "goals_scored": player_id % 7,
        "assists": player_id % 5,
        "penalties_order": None,
        "expected_assists": "1.50",
        "expected_goals": f"{player_id % 9}.25",
        "selected_by_percent": f"{player_id % 40}.1",
        "minutes": 1000 + player_id,
        "yellow_cards": player_id % 5,
        "bonus": player_id % 6,
        "saves": 0,
        "defensive_contribution": player_id % 50,
        "can_select": True,
    }


def make_fixtures():
    fixtures = []
    for gameweek in range(1, GAMEWEEKS + 1):
        for match in range(CLUBS // 2):
            home, away = match + 1, (match + gameweek) % 10 + 11
            if gameweek % 2 == 0:
                home, away = away, home
            done = gameweek <= 18
            fixtures.append(
                {
                    "id": len(fixtures) + 1,
                    "event": gameweek,
                    "kickoff_time": utc(deadline(gameweek) + timedelta(minutes=90)),
                    "team_h": home,
                    "team_a": away,
                    "team_h_score": 1 if done else None,
                    "team_a_score": 0 if done else None,
                    "team_h_difficulty": 2,
                    "team_a_difficulty": 3,
                    "started": done,
                    "finished": done,
                    "finished_provisional": done,
                }
            )
    # One postponed match with no new date.
    fixtures[-1] |= {"event": None, "kickoff_time": None, "started": None}
    return fixtures


def make_history_row(gameweek):
    return {
        "event": gameweek,
        "points": 50,
        "total_points": 50 * gameweek,
        "bank": 13,
        "value": 1012,
        "event_transfers": 0,
        "event_transfers_cost": 0,
    }


def make_picks(gameweek, squad, chip):
    return {
        "active_chip": chip,
        "automatic_subs": [],
        "entry_history": make_history_row(gameweek),
        "picks": [
            {
                "element": element,
                "position": position,
                "multiplier": 2 if position == 11 else int(position < 12),
                "is_captain": position == 11,
                "is_vice_captain": position == 10,
            }
            for position, element in enumerate(squad, start=1)
        ],
    }


def main():
    players = []
    for club in range(1, CLUBS + 1):
        for element_type in SQUAD_SHAPE:
            players.append(make_player(len(players) + 1, club, element_type))

    # One squad: each slot comes from a different club. Order is the starting 11, then the bench.
    slots = [0, 2, 3, 4, 7, 8, 9, 10, 12, 13, 14, 1, 5, 6, 11]
    squad = [club * len(SQUAD_SHAPE) + slot + 1 for club, slot in enumerate(slots)]
    free_hit_squad = [element + 5 * len(SQUAD_SHAPE) for element in squad]

    # Three kinds of flag, including a doubt where the feed gives no percentage.
    by_id = {player["id"]: player for player in players}
    by_id[squad[1]] |= {
        "status": "d",
        "news": "Knock - 75% chance of playing",
        "chance_of_playing_next_round": 75,
    }
    by_id[squad[4]] |= {"status": "d", "news": "Being assessed after illness"}
    by_id[squad[12]] |= {
        "status": "s",
        "news": "Suspended for one match",
        "chance_of_playing_next_round": 0,
    }

    fixtures = make_fixtures()
    files = {
        "bootstrap-static": {
            "events": [
                {
                    "id": gameweek,
                    "name": f"Gameweek {gameweek}",
                    "deadline_time": utc(deadline(gameweek)),
                    "finished": gameweek <= 18,
                    "is_next": gameweek == 19,
                }
                for gameweek in range(1, GAMEWEEKS + 1)
            ],
            "teams": [
                {"id": club, "name": f"Club {club:02}", "short_name": f"C{club:02}"}
                for club in range(1, CLUBS + 1)
            ],
            "elements": players,
            "chips": [
                {"name": name, "number": 1, "start_event": start, "stop_event": stop}
                for start, stop in ((1, 19), (20, 38))
                for name in ("wildcard", "freehit", "bboost", "3xc")
            ],
            "element_types": [
                {"id": 1, "squad_select": 2, "squad_min_play": 1, "squad_max_play": 1},
                {"id": 2, "squad_select": 5, "squad_min_play": 3, "squad_max_play": 5},
                {"id": 3, "squad_select": 5, "squad_min_play": 2, "squad_max_play": 5},
                {"id": 4, "squad_select": 3, "squad_min_play": 1, "squad_max_play": 3},
            ],
            "game_settings": {
                "squad_squadsize": 15,
                "squad_squadplay": 11,
                "squad_team_limit": 3,
                "transfers_sell_on_fee": 0.5,
                "element_sell_at_purchase_price": False,
                "max_extra_free_transfers": 4,
            },
        },
        "fixtures": fixtures,
        "element-summary-1": {
            "fixtures": [
                {
                    "id": fixture["id"],
                    "event": fixture["event"],
                    "kickoff_time": fixture["kickoff_time"],
                    "is_home": fixture["team_h"] == 1,
                    "difficulty": 2,
                }
                for fixture in fixtures
                if 1 in (fixture["team_h"], fixture["team_a"]) and not fixture["finished"]
            ],
            "history": [
                {
                    "fixture": fixture["id"],
                    "round": fixture["event"],
                    "kickoff_time": fixture["kickoff_time"],
                    "opponent_team": fixture["team_a"] + fixture["team_h"] - 1,
                    "was_home": fixture["team_h"] == 1,
                    "minutes": 90,
                    "total_points": 3,
                    "expected_goals": "0.10",
                    "expected_assists": "0.05",
                }
                for fixture in fixtures
                if 1 in (fixture["team_h"], fixture["team_a"]) and fixture["finished"]
            ],
            "history_past": [],
        },
        "entry-1-history": {
            "current": [make_history_row(gameweek) for gameweek in range(1, 19)],
            "past": [],
            "chips": [{"name": "freehit", "time": utc(deadline(18)), "event": 18}],
        },
        "entry-1-event-17-picks": make_picks(17, squad, None),
        "entry-1-event-18-picks": make_picks(18, free_hit_squad, "freehit"),
    }
    for name, content in files.items():
        (FOLDER / f"{name}.json").write_text(json.dumps(content, indent=1) + "\n")
    write_projections([*squad, 48, 63])


def write_projections(player_ids):
    """Two made-up models. Model B has no number for the last player's final gameweek."""
    gameweeks = range(19, 24)
    header = ["source", "captured_at", "player"]
    header += [name for gameweek in gameweeks for name in (f"gw{gameweek}", f"gw{gameweek}_mins")]
    with (FOLDER / "manual_projections.csv").open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        for source, captured, shift in (
            ("Model A", "2030-01-02T06:15:00-05:00", 0.0),
            ("Model B", "2030-01-02T06:20:00-05:00", 0.4),
        ):
            for player_id in player_ids:
                row = [source, captured, f"Player{player_id:03}"]
                for gameweek in gameweeks:
                    points = 2 + (player_id + gameweek) % 5 + shift + (3 if player_id == 63 else 0)
                    if source == "Model B" and (player_id, gameweek) == (165, 20):
                        points += 2
                    missing = source == "Model B" and (player_id, gameweek) == (48, 23)
                    row += ["", ""] if missing else [f"{points:.1f}", 80]
                writer.writerow(row)


if __name__ == "__main__":
    main()
