"""Static destination -> continent map and region aliases (ADR-0005).

The map uses the data's own labels. "America" stays merged (North and South).
Turkey is transcontinental and is mapped to Europe.
"""

CONTINENT_BY_DESTINATION: dict[str, str] = {
    "Albania": "Europe",
    "Argentina": "America",
    "Australia": "Oceania",
    "Bulgaria": "Europe",
    "Cabo Verde": "Africa",
    "Canada": "America",
    "China": "Asia",
    "Colombia": "America",
    "Costa Rica": "America",
    "Croatia": "Europe",
    "Denmark": "Europe",
    "Dominican Republic": "America",
    "Ecuador": "America",
    "Egypt": "Africa",
    "France": "Europe",
    "Greece": "Europe",
    "Guatemala": "America",
    "Hungary": "Europe",
    "Iceland": "Europe",
    "India": "Asia",
    "Indonesia": "Asia",
    "Ireland": "Europe",
    "Italy": "Europe",
    "Japan": "Asia",
    "Korea": "Asia",
    "Kyrgyzstan": "Asia",
    "Latvia": "Europe",
    "Madagascar": "Africa",
    "Maldives": "Asia",
    "Mexico": "America",
    "Morocco": "Africa",
    "Nepal": "Asia",
    "Peru": "America",
    "Philippines": "Asia",
    "Poland": "Europe",
    "Portugal": "Europe",
    "Puerto Rico": "America",
    "Romania": "Europe",
    "Slovenia": "Europe",
    "South Africa": "Africa",
    "Spain": "Europe",
    "Sweden": "Europe",
    "Switzerland": "Europe",
    "Tanzania": "Africa",
    "Thailand": "Asia",
    "Tunisia": "Africa",
    "Turkey": "Europe",
    "United States": "America",
    "Uzbekistan": "Asia",
    "Vietnam": "Asia",
}

# Regions users name that are not a continent in the data, as destinations.
DESTINATIONS_BY_REGION: dict[str, list[str]] = {
    "Latin America": [
        "Argentina",
        "Colombia",
        "Costa Rica",
        "Dominican Republic",
        "Ecuador",
        "Guatemala",
        "Mexico",
        "Peru",
        "Puerto Rico",
    ],
}


# Places users ask for that have no trips in the data (ADR-0020), each with
# the region or continent whose destinations are offered instead. A value is a
# key of `DESTINATIONS_BY_REGION` or a continent of `CONTINENT_BY_DESTINATION`.
# Kept small on purpose: every name costs tokens on every turn.
NEARBY_BY_UNOFFERED_PLACE: dict[str, str] = {
    "Austria": "Europe",
    "Bolivia": "Latin America",
    "Brazil": "Latin America",
    "Cambodia": "Asia",
    "Chile": "Latin America",
    "Cuba": "Latin America",
    "Germany": "Europe",
    "Kenya": "Africa",
    "Namibia": "Africa",
    "Netherlands": "Europe",
    "New Zealand": "Oceania",
    "Panama": "Latin America",
    "Sri Lanka": "Asia",
    "United Kingdom": "Europe",
    "Uruguay": "Latin America",
}


def nearby_destinations(places: list[str]) -> list[str]:
    """Return the offered destinations near the given places with no trips.

    Args:
        places: Names from `NEARBY_BY_UNOFFERED_PLACE`; other names are ignored.

    Returns:
        The destinations of each place's region or continent, sorted, without
        repeats; empty when no name is in the map.
    """
    nearby: set[str] = set()
    for place in places:
        area = NEARBY_BY_UNOFFERED_PLACE.get(place)
        if area is None:
            continue
        nearby.update(
            DESTINATIONS_BY_REGION.get(area)
            or [d for d, c in CONTINENT_BY_DESTINATION.items() if c == area]
        )
    return sorted(nearby)
