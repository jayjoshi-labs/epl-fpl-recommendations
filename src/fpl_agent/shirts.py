"""Original shirt drawings in traditional club colours.

These are drawn here. They copy no badge, sponsor, photo or official shirt image,
because those belong to the clubs, the league and photo agencies.
"""

from html import escape

BODY = (
    "M38 9C30 13 21 16 15 20C9 27 4 40 2 51C8 56 16 59 23 60L29 45C31 62 31 84 29 104"
    "C43 109 67 109 81 104C79 84 79 62 81 45L87 60C94 59 102 56 108 51C106 40 101 27 95 20"
    "C89 16 80 13 72 9C66 19 44 19 38 9Z"
)
SLEEVES = (
    "M30 12.5C24 15 19 17 15 20C9 27 4 40 2 51C8 56 16 59 23 60L29 45C28 34 28 22 30 12.5Z"
    "M80 12.5C86 15 91 17 95 20C101 27 106 40 108 51C102 56 94 59 87 60L81 45C82 34 82 22 80 12.5Z"
)
CUFFS = (
    "M3 46C9 51 17 54 25 55L23 60C16 59 8 56 2 51Z"
    "M107 46C101 51 93 54 85 55L87 60C94 59 102 56 108 51Z"
)
COLLAR = "M38 9C44 19 66 19 72 9L77 11C69 26 41 26 33 11Z"
NECK = "M38 9C44 19 66 19 72 9C64 6 46 6 38 9Z"
SHADE = (
    "M66 21C78 40 70 78 72 106L81 104C79 84 79 62 81 45L87 60C94 59 102 56 108 51"
    "C106 40 101 27 95 20C88 16 82 14 77 11Z"
)
FOLDS = (
    "M31 47C38 53 44 54 50 52M79 47C73 54 68 57 62 57"
    "M31 88C40 93 47 93 54 90M79 78C73 84 67 87 61 87"
)
LIGHT = (
    "M31 16C25 19 19 22 16 26C12 33 9 40 7 47C13 36 20 26 31 16Z"
    "M35 30C33 50 36 76 34 98C41 76 41 50 35 30Z"
)
STRIPES = (33.5, 49.5, 65.5)

# One per page: keeps the stripes inside each shirt.
DEFS = (
    '<svg width="0" height="0" style="position:absolute" aria-hidden="true">'
    f'<clipPath id="torso"><path d="{BODY}"/></clipPath></svg>'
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
UNKNOWN = ("#d9e2dd", "#52645b", "plain")


def shirt(club: str) -> str:
    """One shirt as inline SVG, lit from the left. The page must also include DEFS once."""
    main, second, pattern = CLUBS.get(club, UNKNOWN)
    art = f'<path d="{BODY}" fill="{main}"/>'
    if pattern == "stripes":
        bars = "".join(f"M{x} 0h11v110h-11Z" for x in STRIPES)
        art += f'<path d="{bars}" fill="{second}" clip-path="url(#torso)"/>'
    if pattern != "plain":
        art += f'<path d="{SLEEVES}" fill="{second if pattern == "sleeves" else main}"/>'
    trim = main if pattern == "sleeves" else second
    art += (
        f'<path d="{CUFFS}" fill="{trim}"/><path d="{NECK}" fill="#10212b"/>'
        f'<path d="{COLLAR}" fill="{trim}"/><path d="{SHADE}" fill="#07263d" opacity=".16"/>'
        f'<path d="{LIGHT}" fill="#fff" opacity=".28"/>'
        f'<path d="{FOLDS}" fill="none" stroke="#07263d" stroke-opacity=".2" stroke-width="2.5" '
        'stroke-linecap="round"/><path d="M29 45C28 34 28 24 30 14M81 45C82 34 82 24 80 14" '
        'fill="none" stroke="#07263d" stroke-opacity=".3" stroke-width="1.5"/>'
        f'<path d="{BODY}" fill="none" stroke="#07263d" stroke-opacity=".45" stroke-width="1.5"/>'
    )
    return f'<svg class="kit" viewBox="0 0 110 110" aria-hidden="true">{art}</svg>'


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
