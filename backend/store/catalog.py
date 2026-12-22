import psycopg
from psycopg.rows import dict_row

from catalog import Catalog


def load_catalog_from_db(conn: psycopg.Connection) -> Catalog:
    """Load the ingested catalog, in export order.

    Args:
        conn: An open connection to an ingested database.

    Returns:
        The same catalog `load_catalog` gives for the ingested files.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        trips = cur.execute("SELECT * FROM trips ORDER BY id").fetchall()
        departures = cur.execute(
            "SELECT * FROM departures ORDER BY trip_id, position"
        ).fetchall()
        faqs = cur.execute("SELECT * FROM faqs ORDER BY id").fetchall()
    by_trip: dict[int, list[dict[str, object]]] = {t["id"]: [] for t in trips}
    for departure in departures:
        by_trip[departure["trip_id"]].append(departure)
    return Catalog.model_validate(
        {
            "trips": [t | {"departures": by_trip[t["id"]]} for t in trips],
            "faqs": faqs,
        }
    )
