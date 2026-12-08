#!/usr/bin/env python3
"""Load DEMO data so the customer site has something to show: python3 seed_demo.py --db /tmp/kafe-demo.db

The menu items are invented placeholders, NOT real offerings from these restaurants, so use a throwaway database, never
~/KAFE-data/kafe.db. Then: python3 app/server.py --db /tmp/kafe-demo.db
"""
import argparse
import os
import sys
from datetime import date, datetime, time, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app"))
import orders  # noqa: E402
import seed_db  # noqa: E402

SAMPLE = {   # slug: [(name, description, serves, price_cents, min_units, max_units, dietary, day of the week 0-6)]
    "banzo": [
        ("Falafel & hummus tray", "Falafel, hummus, pita, tabbouleh and pickled veg.", 10, 12000, 3, 8, ["vegan"], 2),
        ("Chicken shawarma family meal", "Shawarma, rice, salad, garlic sauce, pita.", 4, 5200, 4, 12, ["halal"], 3),
    ],
    "upstairs-downstairs-catering": [
        ("Weekly meal-prep pack", "Five portioned lunches with rotating mains and sides.", 5, 6500, 5, 20, ["gluten-free"], 0),
        ("Roasted vegetable lasagna", "Full hotel pan, ready to reheat.", 12, 9500, 2, 6, ["vegetarian"], 2),
    ],
    "just-veggiez": [("Plant-based taco bar", "Seasoned jackfruit, beans, rice, salsa, tortillas.", 10, 11000, 2, 6, ["vegan", "gluten-free"], 4)],
}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True)
    a = ap.parse_args()
    if os.path.abspath(a.db) == os.path.abspath(seed_db.DEFAULT_DB):
        raise SystemExit("Demo data is made up: use a scratch database, not ~/KAFE-data/kafe.db.")
    db = seed_db.ensure_db(a.db)
    today = date.today()
    monday = today + timedelta(days=(7 - today.weekday()) or 7)
    cutoff = datetime.combine(monday - timedelta(days=3), time(17, 0))
    if cutoff <= datetime.now():   # too late for next week: use the one after
        monday, cutoff = monday + timedelta(days=7), cutoff + timedelta(days=7)
    with db:
        try:
            week = orders.open_week(db, monday.isoformat(), cutoff.isoformat())
        except orders.OrderError as e:
            raise SystemExit(f"Nothing added: {e}")
        for slug, items in SAMPLE.items():
            rid = db.execute("SELECT restaurant_id FROM restaurants WHERE slug = ?", (slug,)).fetchone()[0]
            orders.set_restaurant_status(db, rid, "active")
            for name, desc, serves, price, mn, mx, tags, day in items:
                orders.add_offering(db, week["order_week_id"], dict(
                    restaurant_id=rid, name=name, description=desc, serves=serves, price_cents=price, min_units=mn,
                    max_units=mx, dietary=tags, fulfillment_day=(monday + timedelta(days=day)).isoformat()))
    print(f"Demo week of {monday} opened (order cutoff {cutoff:%a %b %d %H:%M}) in {a.db}")


if __name__ == "__main__":
    main()
