import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS restaurants (
    id INTEGER PRIMARY KEY,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    cuisine TEXT,
    ownership TEXT,
    contact TEXT,
    website TEXT,
    status TEXT NOT NULL DEFAULT 'prospect'  -- prospect | active | paused
);
CREATE TABLE IF NOT EXISTS order_weeks (
    id INTEGER PRIMARY KEY,
    week_of TEXT UNIQUE NOT NULL,      -- ISO date of the Monday of the fulfillment week
    order_cutoff TEXT NOT NULL,        -- ISO datetime; no orders after this
    status TEXT NOT NULL DEFAULT 'open' -- open | closed
);
CREATE TABLE IF NOT EXISTS offerings (
    id INTEGER PRIMARY KEY,
    week_id INTEGER NOT NULL REFERENCES order_weeks(id),
    restaurant_id INTEGER NOT NULL REFERENCES restaurants(id),
    name TEXT NOT NULL,
    description TEXT,
    serves INTEGER NOT NULL,           -- people served per unit (e.g. a tray for 10)
    price_cents INTEGER NOT NULL,      -- per unit
    min_units INTEGER NOT NULL DEFAULT 1,  -- total units needed across all orders to cook it
    max_units INTEGER,                 -- kitchen capacity; NULL = unlimited
    dietary TEXT NOT NULL DEFAULT '',  -- comma separated tags
    fulfillment_day TEXT NOT NULL,     -- ISO date the restaurant hands it off
    status TEXT NOT NULL DEFAULT 'listed' -- listed | confirmed | cancelled
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    week_id INTEGER NOT NULL REFERENCES order_weeks(id),
    customer_name TEXT NOT NULL,
    customer_email TEXT NOT NULL,
    organization TEXT,
    delivery_address TEXT,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'placed', -- placed | cancelled
    token TEXT NOT NULL DEFAULT ''          -- secret for customer order lookup / cancel
);
CREATE TABLE IF NOT EXISTS order_lines (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    offering_id INTEGER NOT NULL REFERENCES offerings(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents INTEGER NOT NULL
);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(orders)")}
    if "token" not in cols:  # databases created before the customer site
        conn.execute("ALTER TABLE orders ADD COLUMN token TEXT NOT NULL DEFAULT ''")
    return conn


def seed_restaurants(conn: sqlite3.Connection, json_path: Path) -> int:
    data = json.loads(Path(json_path).read_text())
    n = 0
    for r in data["restaurants"]:
        cur = conn.execute(
            "INSERT OR IGNORE INTO restaurants (slug, name, cuisine, ownership, contact, website)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (r["slug"], r["name"], r.get("cuisine"), r.get("ownership"), r.get("contact"), r.get("website")),
        )
        n += cur.rowcount
    conn.commit()
    return n
