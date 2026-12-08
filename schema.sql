-- KAFE schema. seed_db.ensure_db runs this on every start (IF NOT EXISTS), then adds the updated_at triggers.
-- Workflow states the code acts on are CHECKs; every table has an integer <singular>_id key, created_at and updated_at.

CREATE TABLE IF NOT EXISTS restaurants (
    restaurant_id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    cuisine TEXT,
    ownership TEXT,
    contact TEXT,
    website TEXT,
    status TEXT NOT NULL DEFAULT 'prospect' CHECK (status IN ('prospect', 'active', 'paused')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- One row per fulfillment week. week_of is the Monday; no orders after order_cutoff.
CREATE TABLE IF NOT EXISTS order_weeks (
    order_week_id INTEGER PRIMARY KEY,
    week_of TEXT NOT NULL UNIQUE,
    order_cutoff TEXT NOT NULL CHECK (date(order_cutoff) < week_of),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- A bulk item a restaurant offers for one week: cooked only if min_units are ordered by the cutoff.
CREATE TABLE IF NOT EXISTS offerings (
    offering_id INTEGER PRIMARY KEY,
    order_week_id INTEGER NOT NULL REFERENCES order_weeks (order_week_id),
    restaurant_id INTEGER NOT NULL REFERENCES restaurants (restaurant_id),
    name TEXT NOT NULL CHECK (trim(name) <> ''),
    description TEXT NOT NULL DEFAULT '',
    serves INTEGER NOT NULL CHECK (serves > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    min_units INTEGER NOT NULL DEFAULT 1 CHECK (min_units > 0),
    max_units INTEGER CHECK (max_units IS NULL OR max_units >= min_units),
    fulfillment_day TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'listed' CHECK (status IN ('listed', 'confirmed', 'cancelled')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Dietary tags, one row per tag (never a list in a text column).
CREATE TABLE IF NOT EXISTS offering_tags (
    offering_tag_id INTEGER PRIMARY KEY,
    offering_id INTEGER NOT NULL REFERENCES offerings (offering_id),
    tag TEXT NOT NULL CHECK (tag = lower(trim(tag)) AND tag <> ''),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (offering_id, tag)
);

CREATE TABLE IF NOT EXISTS orders (
    order_id INTEGER PRIMARY KEY,
    order_week_id INTEGER NOT NULL REFERENCES order_weeks (order_week_id),
    customer_name TEXT NOT NULL CHECK (trim(customer_name) <> ''),
    customer_email TEXT NOT NULL CHECK (customer_email LIKE '%_@_%._%'),
    organization TEXT,
    delivery_address TEXT,          -- empty means pickup
    token TEXT NOT NULL UNIQUE,     -- the secret in the customer's order link
    status TEXT NOT NULL DEFAULT 'placed' CHECK (status IN ('placed', 'cancelled')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS order_lines (
    order_line_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders (order_id),
    offering_id INTEGER NOT NULL REFERENCES offerings (offering_id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents > 0),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (order_id, offering_id)
);

CREATE INDEX IF NOT EXISTS offerings_by_week ON offerings (order_week_id);
CREATE INDEX IF NOT EXISTS order_lines_by_offering ON order_lines (offering_id);

-- An offering's fulfillment day falls inside its order week.
CREATE TRIGGER IF NOT EXISTS offerings_day_in_week BEFORE INSERT ON offerings
WHEN NEW.fulfillment_day NOT BETWEEN (SELECT week_of FROM order_weeks WHERE order_week_id = NEW.order_week_id)
                              AND (SELECT date(week_of, '+6 days') FROM order_weeks WHERE order_week_id = NEW.order_week_id)
BEGIN SELECT RAISE(ABORT, 'The ready day must fall within the order week.'); END;

-- Units ordered so far per offering, counting placed orders only.
CREATE VIEW IF NOT EXISTS v_offering_units AS
SELECT f.offering_id, COALESCE(SUM(CASE WHEN o.status = 'placed' THEN l.quantity END), 0) AS units_ordered
FROM offerings f
LEFT JOIN order_lines l ON l.offering_id = f.offering_id
LEFT JOIN orders o ON o.order_id = l.order_id
GROUP BY f.offering_id;
