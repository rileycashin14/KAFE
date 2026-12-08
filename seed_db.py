#!/usr/bin/env python3
"""The KAFE database: create it, bring it up to date, and add the restaurant prospects. Runs on every start (ensure_db).

    python3 seed_db.py [--db ~/KAFE-data/kafe.db]

schema.sql is written with IF NOT EXISTS, so running it again is safe. Then:
- every table gets a trigger that sets updated_at when a row changes;
- sync_restaurants adds restaurants from data/restaurants.json that the database does not have yet. It never changes or
  removes a row, so a restaurant's status (prospect, active, paused) and edits survive updates.
Not built yet: `upgrade` steps for column changes (none needed yet; PartyTrail's seed_db.py shows the pattern).
Python standard library only.
"""
import argparse
import json
import os
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
SCHEMA = os.path.join(ROOT, "schema.sql")
RESTAURANTS = os.path.join(ROOT, "data", "restaurants.json")
DEFAULT_DB = os.path.expanduser("~/KAFE-data/kafe.db")


def connect(path):
    db = sqlite3.connect(path, timeout=10, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def add_updated_at_triggers(db):
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    for t in tables:
        key = db.execute(f"SELECT name FROM pragma_table_info('{t}') WHERE pk = 1").fetchone()[0]
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS {t}_updated_at AFTER UPDATE ON {t}
                       WHEN NEW.updated_at = OLD.updated_at
                       BEGIN UPDATE {t} SET updated_at = datetime('now', 'localtime') WHERE {key} = NEW.{key}; END""")


def sync_restaurants(db, path=RESTAURANTS):
    with open(path) as f:
        data = json.load(f)
    added = 0
    for r in data["restaurants"]:
        cur = db.execute("""INSERT OR IGNORE INTO restaurants (slug, name, cuisine, ownership, contact, website)
                            VALUES (?, ?, ?, ?, ?, ?)""",
                         (r["slug"], r["name"], r.get("cuisine"), r.get("ownership"), r.get("contact"), r.get("website")))
        added += cur.rowcount
    return added


def ensure_db(path=DEFAULT_DB):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    db = connect(path)
    db.execute("PRAGMA journal_mode = WAL")   # readers do not wait for a write (phones polling the menu)
    with open(SCHEMA) as f:
        db.executescript(f.read())
    with db:
        add_updated_at_triggers(db)
        sync_restaurants(db)
    return db


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=DEFAULT_DB)
    a = ap.parse_args()
    ensure_db(a.db).close()
    print("Database ready:", a.db)
