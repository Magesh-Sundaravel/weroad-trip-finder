from catalog import Catalog


def destinations(catalog: Catalog) -> list[str]:
    """Return the catalog's destinations, sorted."""
    return sorted({t.destination for t in catalog.trips})


def continents(catalog: Catalog) -> list[str]:
    """Return the catalog's continents, sorted."""
    return sorted({t.continent for t in catalog.trips})


def travel_types(catalog: Catalog) -> list[str]:
    """Return the catalog's travel types, sorted."""
    return sorted({tt for t in catalog.trips for tt in t.travel_types})


def destination_labels(catalog: Catalog) -> dict[str, list[str]]:
    """Return each destination's labels that differ from its name, sorted."""
    labels: dict[str, set[str]] = {d: set() for d in destinations(catalog)}
    for t in catalog.trips:
        if t.destination_label != t.destination:
            labels[t.destination].add(t.destination_label)
    return {d: sorted(ls) for d, ls in labels.items()}
