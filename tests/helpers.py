"""Shared by the tests: a fresh database in a temporary folder, a clock the tests can move, and a standard week."""
import os
import sys
import tempfile
from datetime import datetime
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))

import orders  # noqa: E402
import seed_db  # noqa: E402

WEEK_OF = "2026-12-14"              # a Monday
CUTOFF = "2026-12-11T17:00"         # the Friday before
BEFORE_CUTOFF = datetime(2026, 12, 9, 12, 0)


def scratch_db():
    folder = tempfile.mkdtemp(prefix="kafe-test-")
    path = os.path.join(folder, "test.db")
    db = seed_db.ensure_db(path)
    db.isolation_level = None   # autocommit: each test step is saved at once, like one request
    return db, path


class Clock:
    """Replaces orders.now; set .t to move time. Use as clock = Clock.start(testcase)."""
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t

    @classmethod
    def start(cls, case, t=BEFORE_CUTOFF):
        clock = cls(t)
        patch = mock.patch.object(orders, "now", clock)
        patch.start()
        case.addCleanup(patch.stop)
        return clock


def activate(db, slug):
    rid = db.execute("SELECT restaurant_id FROM restaurants WHERE slug = ?", (slug,)).fetchone()[0]
    orders.set_restaurant_status(db, rid, "active")
    return rid


def setup_week(db):
    """An open week with Banzo's falafel tray: serves 10, $120, cooked from 3 trays, at most 5."""
    week = orders.open_week(db, WEEK_OF, CUTOFF)
    banzo = activate(db, "banzo")
    tray = orders.add_offering(db, week["order_week_id"], dict(
        restaurant_id=banzo, name="Falafel tray", serves=10, price_cents=12000, min_units=3, max_units=5,
        dietary=["Vegan"], fulfillment_day="2026-12-16"))
    return week, banzo, tray


def order(db, week, tray, qty, who="Acme"):
    return orders.place_order(db, week["order_week_id"], dict(
        customer_name=who, customer_email="ops@example.com", lines=[dict(offering_id=tray["offering_id"], quantity=qty)]))
