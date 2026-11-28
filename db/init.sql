CREATE TABLE IF NOT EXISTS events (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS seats (
    id SERIAL PRIMARY KEY,
    event_id INT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    UNIQUE (event_id, label)
);

CREATE TABLE IF NOT EXISTS reservations (
    id SERIAL PRIMARY KEY,
    seat_id INT NOT NULL UNIQUE REFERENCES seats(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reservation_history (
    id SERIAL PRIMARY KEY,
    reservation_id INT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('created', 'updated', 'deleted')),
    changed_by TEXT NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    old_data JSONB,
    new_data JSONB
);

CREATE INDEX IF NOT EXISTS idx_reservation_history_reservation_id
    ON reservation_history (reservation_id);

INSERT INTO events (name) VALUES
    ('Koncert'),
    ('Seans filmowy');

INSERT INTO seats (event_id, label)
SELECT e.id, r.row_letter || n.num
FROM events e
CROSS JOIN (VALUES ('A'), ('B')) AS r(row_letter)
CROSS JOIN generate_series(1, 5) AS n(num)
ORDER BY e.id, r.row_letter, n.num;