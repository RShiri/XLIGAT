"""
Ligat HaAl — primary/secondary colours for the clubs, for the PNG renderer and the Match Centre's colour clash guard.
``get_team_colors`` matches by exact name, then case-insensitively, then accent-folded, then a neutral grey.
"""

import unicodedata

LIGAT_TEAM_COLORS: dict[str, dict[str, str]] = {
    "Maccabi Tel Aviv":   {"primary": "#FFD700", "secondary": "#003A8C"},
    "Hapoel Tel Aviv":    {"primary": "#D50000", "secondary": "#FFFFFF"},
    "Maccabi Haifa":      {"primary": "#00843D", "secondary": "#FFFFFF"},
    "Hapoel Beer Sheva":  {"primary": "#C8102E", "secondary": "#FFFFFF"},
    "Beitar Jerusalem":   {"primary": "#FFD200", "secondary": "#000000"},
    "Hapoel Jerusalem FC": {"primary": "#E30613", "secondary": "#000000"},
    "Hapoel Haifa":       {"primary": "#D2001F", "secondary": "#FFFFFF"},
    "Hapoel Petah Tikva": {"primary": "#0047AB", "secondary": "#FFFFFF"},
    "Maccabi Petach Tikva": {"primary": "#1F2A44", "secondary": "#FFFFFF"},
    "Maccabi Netanya":    {"primary": "#FFCC00", "secondary": "#000000"},
    "Bnei Sakhnin":       {"primary": "#D2001F", "secondary": "#FFFFFF"},
    "Hapoel Ironi Kiryat Shmona": {"primary": "#0072CE", "secondary": "#FFFFFF"},
    "Ironi Tiberias":     {"primary": "#00A3E0", "secondary": "#FFFFFF"},
    "Hapoel Ramat Gan":   {"primary": "#C8102E", "secondary": "#00843D"},
}

# Drop-in alias so the ported renderer.py (which imports WC2026_TEAM_COLORS) works unchanged.
WC2026_TEAM_COLORS = LIGAT_TEAM_COLORS


def _fold(name: str) -> str:
    """Case- and accent-insensitive lookup key: e.g. 'Nott'm Forest' variants fold together."""
    stripped = unicodedata.normalize("NFKD", (name or "").strip())
    return "".join(c for c in stripped if not unicodedata.combining(c)).casefold()


def get_team_colors(team_name: str, fallback_home: bool = True) -> dict[str, str]:
    """Return {'primary': hex, 'secondary': hex} for a team."""
    name_clean = (team_name or "").strip()
    if name_clean in LIGAT_TEAM_COLORS:
        return LIGAT_TEAM_COLORS[name_clean]
    lower = name_clean.lower()
    for k, v in LIGAT_TEAM_COLORS.items():
        if k.lower() == lower:
            return v
    # Accent-fold before giving up: a feed occasionally sends a diacritic variant of an
    # otherwise-known name, and a miss here silently renders the club grey in the PNGs.
    folded = _fold(name_clean)
    for k, v in LIGAT_TEAM_COLORS.items():
        if _fold(k) == folded:
            return v
    return {"primary": "#6b7a99" if fallback_home else "#4a5870", "secondary": "#FFFFFF"}
