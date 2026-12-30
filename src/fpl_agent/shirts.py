"""Original shirt drawings in traditional club colours, with the club's short name on the chest.

These are drawn here. They copy no badge, sponsor, photo or official shirt image,
because those belong to the clubs, the league and photo agencies.
"""

from html import escape

TORSO = (
    "M42 7C36 9 30 10 25 12.5C20 26 20 44 21 61C22 88 21 114 20 139C40 145 66 146 88 142"
    "C88 114 89 88 89.5 62C91 42 89 24 82 8L75 5C70 11 63 16 56 17C50 15 46 12 42 7Z"
)
NEAR_SLEEVE = "M82 8C94 11 101 18 104 32L109 58C104 63 96 65 89.5 63.5C91 42 89 24 82 8Z"
FAR_SLEEVE = "M25 12.5C15 16 13 26 12 38L9 58C12 62 17 63 21 62C20 44 20 26 25 12.5Z"
CUFFS = (
    "M108.3 54.5L109 58C104 63 96 65 89.5 63.5L89.8 60C96 61 103 59 108.3 54.5Z"
    "M9.5 54.5L9 58C12 62 17 63 21 62L20.9 58.5C17 59.5 12.5 58 9.5 54.5Z"
)
NECK = "M42 7C50 2.5 66 1.5 75 5C70 11 63 16 56 17C50 15 46 12 42 7Z"
COLLAR = "M42 7C46 12 50 15 56 17C63 16 70 11 75 5"
SEAMS = "M82 8C89 24 91 42 89.5 62M25 12.5C20 26 20 44 21 61M20.5 135C40 141 66 142 88 138"
# Each stripe narrows towards the far side, as the shirt is turned.
STRIPES = (
    "M27 0H34C31 50 32 100 31 150H24C25 100 24 50 27 0Z"
    "M43 0H51C48 50 48 100 47 150H38C40 100 40 50 43 0Z"
    "M61 0H70C68 50 67 100 66 150H56C58 100 58 50 61 0Z"
    "M79 0H92V150H77C78 100 79 50 79 0Z"
)


def _stops(colour: str, *points: tuple[float, float]) -> str:
    return "".join(
        f'<stop offset="{at}" stop-color="{colour}" stop-opacity="{opacity}"/>'
        for at, opacity in points
    )


# The light, folds and floor shadow are the same for every shirt, so the page holds them once.
DEFS = (
    '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>'
    f'<clipPath id="torso"><path d="{TORSO}"/></clipPath>'
    '<linearGradient id="turn" gradientUnits="userSpaceOnUse" x1="19" x2="91">'
    + _stops("#050d18", (0, 0.42), (0.14, 0.12), (0.34, 0), (0.62, 0.06), (0.8, 0.3), (1, 0.62))
    + '</linearGradient><linearGradient id="shine" gradientUnits="userSpaceOnUse" x1="19" x2="91">'
    + _stops("#fff", (0.12, 0), (0.33, 0.24), (0.58, 0))
    + '</linearGradient><linearGradient id="drop" x2="0" y2="1">'
    + _stops("#050d18", (0, 0), (0.55, 0.02), (1, 0.26))
    + '</linearGradient><linearGradient id="near" gradientUnits="userSpaceOnUse" x1="84" y1="44" '
    'x2="106" y2="30">'
    + _stops("#050d18", (0, 0.6), (0.45, 0.14), (0.75, 0), (1, 0.22))
    + '</linearGradient><linearGradient id="far" gradientUnits="userSpaceOnUse" x1="9" x2="24">'
    + _stops("#050d18", (0, 0.3), (0.45, 0.06), (1, 0.5))
    + '</linearGradient><radialGradient id="fold">'
    + _stops("#050d18", (0, 0.34), (1, 0))
    + '</radialGradient><radialGradient id="glint">'
    + _stops("#fff", (0, 0.3), (1, 0))
    + '</radialGradient><radialGradient id="floor">'
    + _stops("#050d18", (0, 0.75), (0.45, 0.35), (1, 0))
    + '</radialGradient><symbol id="light" viewBox="0 0 120 156">'
    '<g clip-path="url(#torso)"><g fill="url(#fold)">'
    '<ellipse cx="78" cy="66" rx="24" ry="5" transform="rotate(-32 78 66)"/>'
    '<ellipse cx="30" cy="68" rx="17" ry="4" transform="rotate(34 30 68)"/>'
    '<ellipse cx="66" cy="96" rx="4" ry="36" transform="rotate(7 66 96)"/>'
    '<ellipse cx="38" cy="112" rx="3" ry="28" transform="rotate(-5 38 112)"/>'
    '<ellipse cx="57" cy="24" rx="20" ry="5"/></g><g fill="url(#glint)">'
    '<ellipse cx="57" cy="100" rx="5" ry="36" transform="rotate(6 57 100)"/>'
    '<ellipse cx="68" cy="58" rx="22" ry="4" transform="rotate(-32 68 58)"/>'
    '<ellipse cx="34" cy="30" rx="8" ry="16"/></g></g>'
    f'<path d="{TORSO}" fill="url(#shine)"/><path d="{TORSO}" fill="url(#turn)"/>'
    f'<path d="{TORSO}" fill="url(#drop)"/><path d="{NEAR_SLEEVE}" fill="url(#near)"/>'
    f'<path d="{FAR_SLEEVE}" fill="url(#far)"/>'
    f'<path d="{SEAMS}" fill="none" stroke="#050d18" stroke-opacity=".32" stroke-width=".8"/>'
    "</symbol></defs></svg>"
)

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
# Where the second colour would be hard to read on the shirt.
TEXT = {"MCI": "#12305c", "MUN": "#ffffff"}
UNKNOWN = ("#d9e2dd", "#52645b", "plain")


def shirt(club: str) -> str:
    """One shirt as inline SVG, turned to the side. The page must also include DEFS once."""
    main, second, pattern = CLUBS.get(club, UNKNOWN)
    sleeves = second if pattern == "sleeves" else main
    trim = main if pattern == "sleeves" else second
    stripes = ""
    text = f'fill="{TEXT.get(club, second)}"'
    if pattern == "stripes":
        stripes = f'<path d="{STRIPES}" fill="{second}" clip-path="url(#torso)"/>'
        text = 'fill="#fff" stroke="#10212b" stroke-width="4" paint-order="stroke"'
    return (
        '<svg class="kit" viewBox="0 0 120 156" aria-hidden="true">'
        '<ellipse cx="55" cy="149" rx="52" ry="6" fill="url(#floor)"/>'
        f'<path d="{FAR_SLEEVE}{NEAR_SLEEVE}" fill="{sleeves}"/>'
        f'<path d="{CUFFS}" fill="{trim}"/><path d="{TORSO}" fill="{main}"/>{stripes}'
        f'<path d="{NECK}" fill="{main}"/><path d="{NECK}" fill="#050d18" opacity=".62"/>'
        f'<path d="{COLLAR}" fill="none" stroke="{trim}" stroke-width="3.4"/>'
        f'<text x="51" y="60" text-anchor="middle" font-size="19" font-weight="800" {text}>'
        f'{escape(club)}</text><use href="#light"/></svg>'
    )


GLOVE = (
    '<svg class="tag glove" viewBox="0 0 22 22" role="img"><title>Goalkeeper</title>'
    '<circle cx="11" cy="11" r="10.5" fill="#ffd23f"/><path d="M7.4 17.5V13L4.6 10.4a1.2 1.2 0 0 1 '
    "1.7-1.7l1.3 1V5.6a1.1 1.1 0 0 1 2.2 0V4.7a1.1 1.1 0 0 1 2.2 0v.7a1.1 1.1 0 0 1 2.2 0v1.2a1.1 "
    '1.1 0 0 1 2.2 0V12q0 2-1 3.4v2.1Z" fill="#10212b"/>'
    '<path d="M7.4 15.4h8" stroke="#ffd23f" stroke-width="1.1"/></svg>'
)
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
