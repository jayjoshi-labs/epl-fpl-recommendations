"""Works out the current team from FPL's public records, plus moves made since the last deadline.

FPL does not show those recent moves without a login, so they are typed in. Everything else is
calculated, and anything that does not add up is an error rather than a guess.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from .models import Bootstrap, EntryHistory, Picks, TransferRecord, format_price
from .rules import UNLIMITED_TRANSFER_CHIPS, TeamState, Transfer, selling_price, transfer_cost


class TeamError(ValueError):
    """FPL's records do not add up, so the team cannot be trusted."""


@dataclass(frozen=True)
class RecentMove:
    transfer: Transfer
    paid: int | None  # None means today's price


@dataclass(frozen=True)
class Confirmation:
    """What was typed in. The bank and free transfers are optional checks on the calculation."""

    gameweek: int
    confirmed_at: datetime
    moves: Sequence[RecentMove]
    bank: int | None = None
    free_transfers: int | None = None


@dataclass(frozen=True)
class BuiltTeam:
    state: TeamState
    paid: dict[int, int]
    notes: list[str]


def free_transfers_now(history: EntryHistory, most: int) -> int:
    """Free transfers at the start of the next gameweek, before any new move.

    One arrives each gameweek, up to the limit. A Wildcard or Free Hit keeps the saved ones and
    adds none. Each week's points cost must match FPL's, which proves the count so far.
    """
    chips = {play.event: play.name for play in history.chips}
    weeks = sorted(history.current, key=lambda week: week.event)
    free = 1  # for the gameweek after the first, when transfers are unlimited
    for week in weeks[1:]:
        chip = chips.get(week.event)
        used, cost = transfer_cost(week.event_transfers, free, chip)
        if cost != week.event_transfers_cost:
            raise TeamError(
                f"free transfers do not add up: GW{week.event} cost {week.event_transfers_cost} "
                f"points on FPL, but {cost} by our count. Type free_transfers and my_team.yaml"
            )
        if chip not in UNLIMITED_TRANSFER_CHIPS:
            free = min(free - used + 1, most)
    return free


def purchase_prices(
    feed: Bootstrap, picks: Picks, history: EntryHistory, records: Sequence[TransferRecord]
) -> dict[int, int]:
    """What was paid for each player in a lasting squad."""
    free_hits = {play.event for play in history.chips if play.name == "freehit"}
    last = picks.entry_history.event
    lasting = [item for item in records if item.event <= last and item.event not in free_hits]

    # FPL's transfer list must cover every ordinary transfer it counted.
    listed = Counter(item.event for item in lasting)
    unlimited = {play.event for play in history.chips if play.name in UNLIMITED_TRANSFER_CHIPS}
    for week in history.current:
        ordinary = week.event <= last and week.event not in unlimited
        if ordinary and listed[week.event] != week.event_transfers:
            raise TeamError(
                f"FPL lists {listed[week.event]} transfers for GW{week.event} "
                f"but counted {week.event_transfers}"
            )

    players = {player.id: player for player in feed.elements}
    paid = {}
    for pick in picks.picks:
        if pick.element not in players:
            raise TeamError(f"player {pick.element} is in the squad but not in the feed")
        bought = [item for item in lasting if item.element_in == pick.element]
        if bought:
            paid[pick.element] = max(bought, key=lambda item: item.time).element_in_cost
        else:
            # Owned since the first gameweek, so bought at the starting price.
            player = players[pick.element]
            paid[pick.element] = player.now_cost - player.cost_change_start
    return paid


def build_team(
    feed: Bootstrap,
    picks: Picks,
    history: EntryHistory,
    records: Sequence[TransferRecord],
    confirmed: Confirmation,
    most_free: int,
    next_gameweek: int,
) -> BuiltTeam:
    if confirmed.gameweek != next_gameweek:
        raise TeamError(
            f"my_moves.yaml is for GW{confirmed.gameweek}, but GW{next_gameweek} is next. "
            "Update it, and clear any old moves"
        )
    players = {player.id: player for player in feed.elements}
    paid = purchase_prices(feed, picks, history, records)
    bank = max(history.current, key=lambda week: week.event).bank
    notes = [f"Squad built from FPL's GW{picks.entry_history.event} record"]

    for move in confirmed.moves:
        out, into = players[move.transfer.out], players[move.transfer.into]
        if out.id not in paid:
            raise TeamError(f"my_moves.yaml sells {out.web_name}, who is not in the squad")
        if into.id in paid:
            raise TeamError(f"my_moves.yaml buys {into.web_name}, who is already in the squad")
        price = into.now_cost if move.paid is None else move.paid
        bank += selling_price(paid.pop(out.id), out.now_cost) - price
        paid[into.id] = price
        notes.append(f"Added your move: {out.web_name} to {into.web_name}")

    start = free_transfers_now(history, most_free)
    free = start - transfer_cost(len(confirmed.moves), start, None)[0]
    if confirmed.bank is not None and confirmed.bank != bank:
        notes.append(
            f"Using your bank of {format_price(confirmed.bank)}. Our sum gives "
            f"{'-' if bank < 0 else ''}{format_price(abs(bank))}, as prices may have moved"
        )
        bank = confirmed.bank
    if confirmed.free_transfers is not None and confirmed.free_transfers != free:
        notes.append(
            f"Using your {confirmed.free_transfers} free transfers. Our count gives {free}"
        )
        free = confirmed.free_transfers

    selling = {
        player_id: selling_price(price, players[player_id].now_cost)
        for player_id, price in paid.items()
    }
    state = TeamState(confirmed.gameweek, confirmed.confirmed_at, bank, free, selling)
    return BuiltTeam(state, paid, notes)
