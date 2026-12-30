"""The stadium drawing at the top of the page. Original artwork, no outside images."""


def _lamps(x: int) -> str:
    lamps = "".join(
        f'<circle cx="{x + dx}" cy="{172 + dy}" r="9"/>'
        for dy in (0, 26, 52)
        for dx in (-52, -26, 0, 26, 52)
    )
    return (
        f'<path d="M{x - 7} 240h14l12 330h-38Z" fill="#0a2030"/>'
        f'<rect x="{x - 72}" y="152" width="144" height="92" rx="8" fill="#0a2030"/>'
        f'<circle cx="{x}" cy="198" r="190" fill="url(#glow)"/><g fill="#fffbe6">{lamps}</g>'
    )


def _stripes() -> str:
    """Mown stripes that narrow towards the far touchline."""
    bands = []
    for index in range(0, 16, 2):
        near = (-1000 + index * 215, -1000 + (index + 1) * 215)
        far = (60 + index * 82.5, 60 + (index + 1) * 82.5)
        bands.append(f"M{far[0]} 640L{far[1]} 640L{near[1]} 900L{near[0]} 900Z")
    return "".join(bands)


STADIUM = f"""<svg class="scene" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMax slice"
aria-hidden="true"><defs>
<linearGradient id="sky" x2="0" y2="1"><stop stop-color="#07263d"/><stop offset=".38"
stop-color="#0f5472"/><stop offset=".58" stop-color="#e8744a"/><stop offset=".68"
stop-color="#ffc46b"/></linearGradient>
<radialGradient id="glow"><stop stop-color="#fff6cf" stop-opacity=".75"/><stop offset="1"
stop-color="#fff6cf" stop-opacity="0"/></radialGradient>
<linearGradient id="beam" x2="0" y2="1"><stop stop-color="#fff6cf" stop-opacity=".3"/>
<stop offset="1" stop-color="#fff6cf" stop-opacity="0"/></linearGradient>
<linearGradient id="grass" x2="0" y2="1"><stop stop-color="#1f8f4a"/><stop offset="1"
stop-color="#2fb457"/></linearGradient>
<pattern id="crowd" width="46" height="26" patternUnits="userSpaceOnUse"><g>
<circle cx="5" cy="7" r="4" fill="#ff6b4a"/><circle cx="16" cy="6" r="4" fill="#f4e3c8"/>
<circle cx="27" cy="8" r="4" fill="#3fa7c9"/><circle cx="39" cy="6" r="4" fill="#ffc46b"/>
<circle cx="10" cy="19" r="4" fill="#3fa7c9"/><circle cx="22" cy="20" r="4" fill="#e9503a"/>
<circle cx="33" cy="19" r="4" fill="#f4e3c8"/><circle cx="44" cy="20" r="4" fill="#7fc8dc"/></g>
</pattern></defs>
<rect width="1440" height="900" fill="url(#sky)"/>
<path d="M0 455Q720 548 1440 455V650H0Z" fill="#123c50"/>
<path d="M0 478Q720 570 1440 478V545Q720 612 0 545Z" fill="url(#crowd)"/>
<path d="M0 562Q720 624 1440 562V650H0Z" fill="#0c2c3d"/>
<path d="M0 575Q720 634 1440 575V650H0Z" fill="url(#crowd)"/>
<path d="M0 425Q720 528 1440 425V462Q720 556 0 462Z" fill="#0a2030"/>
{_lamps(240)}{_lamps(1200)}
<path d="M240 200L560 900H-100Z M1200 200L880 900H1540Z" fill="url(#beam)"/>
<rect y="628" width="1440" height="16" fill="#fff"/>
<rect y="640" width="1440" height="260" fill="url(#grass)"/>
<path d="{_stripes()}" fill="#0b5a2c" opacity=".22"/>
<g fill="none" stroke="#fff" stroke-width="5" opacity=".9"><path d="M500 652L350 800H1090L940 652"/>
<path d="M600 652L560 710H880L840 652"/></g>
<g stroke="#fff" stroke-opacity=".5" stroke-width="1.5"><path d="M610 552v96M635 552v96M660 552v96
M685 552v96M710 552v96M735 552v96M760 552v96M785 552v96M810 552v96M590 572h260M590 592h260
M590 612h260M590 632h260"/></g>
<path d="M588 654V548H852V654" fill="none" stroke="#fff" stroke-width="8"/></svg>"""

PITCH = """<svg class="lines" viewBox="0 0 1200 760" preserveAspectRatio="xMidYMid slice"
aria-hidden="true"><g fill="none" stroke="#fff" stroke-opacity=".25" stroke-width="4">
<path d="M300 -10V120H900V-10M450 -10V46H750V-10M510 120Q600 178 690 120"/>
<path d="M-10 750H1210"/><circle cx="600" cy="750" r="130"/></g></svg>"""
