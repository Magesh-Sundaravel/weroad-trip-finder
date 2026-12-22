-- Rebuilt by every ingest (store/ingest.py). Column names match the catalog models.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS fuzzystrmatch;

DROP TABLE IF EXISTS search_words, search_chunks, departures, trips, faqs;

CREATE TABLE trips (
    id                integer PRIMARY KEY,
    slug              text NOT NULL,
    url               text NOT NULL,
    title             text NOT NULL,
    destination       text NOT NULL,
    continent         text NOT NULL,
    destination_label text NOT NULL,
    number_of_days    integer NOT NULL CHECK (number_of_days > 0),
    starting_place    text NOT NULL,
    ending_place      text NOT NULL,
    travel_style      text NOT NULL,
    travel_types      jsonb NOT NULL,
    moods             jsonb NOT NULL,
    physical_rating   text NOT NULL,
    short_description text,
    description       text NOT NULL,
    rating            jsonb,
    itinerary         jsonb NOT NULL
);

CREATE TABLE departures (
    id                    text PRIMARY KEY,
    trip_id               integer NOT NULL REFERENCES trips (id),
    position              integer NOT NULL, -- order in the export
    start_date            date NOT NULL,
    end_date              date NOT NULL CHECK (end_date >= start_date),
    price_eur             integer NOT NULL CHECK (price_eur >= 0),
    base_price_eur        integer,
    sales_status          text NOT NULL,
    is_confirmed          boolean NOT NULL,
    max_pax               integer NOT NULL,
    seats_left            integer NOT NULL CHECK (seats_left >= 0),
    pax_booked            integer NOT NULL,
    private_room_bookable boolean NOT NULL,
    is_women_only         boolean NOT NULL,
    age_band              text NOT NULL,
    UNIQUE (trip_id, position)
);

CREATE TABLE faqs (
    id          integer PRIMARY KEY,
    scope       text NOT NULL,
    destination text,
    title       text NOT NULL,
    body        text NOT NULL,
    url         text NOT NULL
);

-- One row per title, sentence, day title or highlight, so a match points at one idea.
CREATE TABLE search_chunks (
    trip_id   integer NOT NULL REFERENCES trips (id),
    kind      text NOT NULL,
    content   text NOT NULL,
    words     tsvector NOT NULL,
    embedding vector(384) NOT NULL
);
CREATE INDEX ON search_chunks USING gin (words);
-- No vector index: an exact scan of ~1,300 rows is fast and never misses a match.

-- Every word in the catalog, for typo correction.
CREATE TABLE search_words (
    word text PRIMARY KEY,
    stem text NOT NULL,
    uses integer NOT NULL
);
