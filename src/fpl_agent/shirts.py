"""Original shirt drawings in club colours.

These are simple shapes drawn here. They copy no badge, sponsor, photo or official shirt image,
because those belong to the clubs, the league and photo agencies.
"""

from html import escape

BODY = "M21 6 L10 11 L2 25 L12 31 L16 26 V58 H48 V26 L52 31 L62 25 L54 11 L43 6 Q32 15 21 6 Z"
SLEEVES = "M10 11 L2 25 L12 31 L16 26 V8.3 Z M54 11 L62 25 L52 31 L48 26 V8.3 Z"
COLLAR = "M21 6 Q32 15 43 6"
STRIPES = (18, 30, 42)

# short name: main colour, second colour, pattern
CLUBS = {
    "ARS": ("#d8141c", "#ffffff", "sleeves"),
    "AVL": ("#6f1239", "#9cc7ea", "sleeves"),
    "BHA": ("#0b57b7", "#ffffff", "stripes"),
    "BOU": ("#cf1020", "#151515", "stripes"),
    "BRE": ("#d8141c", "#ffffff", "stripes"),
    "CHE": ("#1040a0", "#ffffff", "plain"),
    "COV": ("#7cc3ee", "#12305c", "plain"),
    "CRY": ("#1b458f", "#c4122e", "stripes"),
    "EVE": ("#12459b", "#ffffff", "plain"),
    "FUL": ("#ffffff", "#151515", "plain"),
    "HUL": ("#f5a01e", "#151515", "stripes"),
    "IPS": ("#1a4fa3", "#ffffff", "sleeves"),
    "LEE": ("#ffffff", "#1d428a", "plain"),
    "LIV": ("#c0101f", "#ffffff", "plain"),
    "MCI": ("#8cc4ea", "#ffffff", "plain"),
    "MUN": ("#d3121d", "#151515", "plain"),
    "NEW": ("#ffffff", "#151515", "stripes"),
    "NFO": ("#d5101b", "#ffffff", "plain"),
    "SUN": ("#e01a22", "#ffffff", "stripes"),
    "TOT": ("#ffffff", "#132257", "plain"),
}
UNKNOWN = ("#d9e2dd", "#52645b", "plain")
KEEPER = ("#f3cf3a", "#23302a", "plain")


def shirt(club: str, keeper: bool = False, label: bool = True) -> str:
    """One shirt as inline SVG. Keepers wear yellow so they stand out."""
    main, second, pattern = KEEPER if keeper else CLUBS.get(club, UNKNOWN)
    art = f'<path d="{BODY}" fill="{main}"/>'
    if pattern == "sleeves":
        art += f'<path d="{SLEEVES}" fill="{second}"/>'
    elif pattern == "stripes":
        art += "".join(
            f'<rect x="{x}" y="11" width="5" height="47" fill="{second}"/>' for x in STRIPES
        )
    trim = second if pattern == "plain" else main
    art += f'<path d="{COLLAR}" fill="none" stroke="{trim}" stroke-width="3"/>'
    art += f'<path d="{BODY}" fill="none" stroke="#14231c" stroke-opacity=".55"/>'
    if label:
        art += (
            '<rect x="16.5" y="29" width="31" height="15" rx="3" fill="#14231c"/>'
            '<text x="32" y="40.5" text-anchor="middle" font-size="11.5" font-weight="700" '
            f'fill="#fff">{escape(club)}</text>'
        )
    return f'<svg class="kit" viewBox="0 0 64 62" aria-hidden="true">{art}</svg>'


BOOKING = (
    '<svg class="tag" viewBox="0 0 22 22" role="img"><title>One yellow card from a ban</title>'
    '<rect x="5" y="2" width="12" height="18" rx="2" fill="#ffd52e" stroke="#14231c"/></svg>'
)


def fitness(text: str) -> str:
    return (
        f'<svg class="tag" viewBox="0 0 22 22" role="img"><title>{escape(text)}</title>'
        '<circle cx="11" cy="11" r="10" fill="#fff" stroke="#14231c"/>'
        '<path d="M11 5v12M5 11h12" stroke="#c8321f" stroke-width="4"/></svg>'
    )
