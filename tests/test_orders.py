"""The weekly cycle (app/orders.py): open a week, list offerings, order, close, production sheets."""
import sqlite3
import unittest
from datetime import datetime

from helpers import CUTOFF, WEEK_OF, Clock, activate, order, scratch_db, setup_week

import orders  # noqa: E402


class WeeklyCycle(unittest.TestCase):
    def setUp(self):
        self.db, _ = scratch_db()
        self.clock = Clock.start(self)

    def test_prospects_are_seeded_and_kept(self):
        rs = orders.list_restaurants(self.db)
        self.assertEqual(len(rs), 19)
        self.assertTrue(all(r["status"] == "prospect" for r in rs))
        self.assertNotIn("Tutto Pasta", [r["name"] for r in rs])

    def test_week_rules(self):
        with self.assertRaisesRegex(orders.OrderError, "Monday"):
            orders.open_week(self.db, "2026-12-15", CUTOFF)
        with self.assertRaisesRegex(orders.OrderError, "before the week"):
            orders.open_week(self.db, WEEK_OF, "2026-12-14T09:00")
        orders.open_week(self.db, WEEK_OF, CUTOFF)
        with self.assertRaises(orders.OrderError) as e:
            orders.open_week(self.db, WEEK_OF, CUTOFF)
        self.assertEqual(e.exception.status, 409)

    def test_only_active_restaurants_can_list(self):
        week = orders.open_week(self.db, WEEK_OF, CUTOFF)
        with self.assertRaisesRegex(orders.OrderError, "active"):
            orders.add_offering(self.db, week["order_week_id"], dict(
                restaurant_id=1, name="x", serves=1, price_cents=1, fulfillment_day=WEEK_OF))

    def test_ready_day_inside_the_week(self):
        week = orders.open_week(self.db, WEEK_OF, CUTOFF)
        rid = activate(self.db, "banzo")
        with self.assertRaisesRegex(orders.OrderError, "within the order week"):
            orders.add_offering(self.db, week["order_week_id"], dict(
                restaurant_id=rid, name="x", serves=1, price_cents=1, fulfillment_day="2026-12-21"))

    def test_full_cycle_confirms_when_minimum_met(self):
        week, _, tray = setup_week(self.db)
        wid = week["order_week_id"]
        self.assertEqual(order(self.db, week, tray, 2)["total_cents"], 24000)
        order(self.db, week, tray, 2, "Beta Co")
        with self.assertRaisesRegex(orders.OrderError, "Only 1"):   # capacity 5
            order(self.db, week, tray, 2)
        item = orders.menu(self.db, wid)[0]
        self.assertEqual((item["units_ordered"], item["units_remaining"], item["dietary"]), (4, 1, ["vegan"]))

        with self.assertRaisesRegex(orders.OrderError, "after its order cutoff"):
            orders.close_week(self.db, wid)
        self.clock.t = datetime(2026, 12, 11, 18, 0)
        with self.assertRaisesRegex(orders.OrderError, "closed"):
            order(self.db, week, tray, 1)
        self.assertEqual(orders.close_week(self.db, wid), {"confirmed": [tray["offering_id"]], "cancelled": []})

        sheet = orders.production(self.db, wid)[0]
        self.assertEqual(sheet["restaurant"], "Banzo")
        self.assertEqual((sheet["items"][0]["units"], sheet["items"][0]["servings"], sheet["payout_cents"]), (4, 40, 48000))

    def test_cancelled_when_minimum_missed(self):
        week, _, tray = setup_week(self.db)
        placed = order(self.db, week, tray, 2)
        order(self.db, week, tray, 1)
        orders.cancel_order(self.db, placed["order_id"], placed["token"])
        self.clock.t = datetime(2026, 12, 12)
        self.assertEqual(orders.close_week(self.db, week["order_week_id"])["cancelled"], [tray["offering_id"]])
        self.assertEqual(orders.production(self.db, week["order_week_id"]), [])


class CustomerOrders(unittest.TestCase):
    def setUp(self):
        self.db, _ = scratch_db()
        self.clock = Clock.start(self)
        self.week, _, self.tray = setup_week(self.db)

    def test_open_weeks(self):
        self.assertEqual([w["order_week_id"] for w in orders.list_weeks(self.db, open_only=True)], [self.week["order_week_id"]])
        self.clock.t = datetime(2026, 12, 11, 17, 1)
        self.assertEqual(orders.list_weeks(self.db, open_only=True), [])
        self.assertFalse(orders.list_weeks(self.db)[0]["accepting_orders"])

    def test_lookup_needs_the_token(self):
        placed = order(self.db, self.week, self.tray, 2)
        oid, token = placed["order_id"], placed["token"]
        for bad in ("wrong", None, ""):
            with self.assertRaises(orders.OrderError) as e:
                orders.order_detail(self.db, oid, bad)
            self.assertEqual(e.exception.status, 404)
        d = orders.order_detail(self.db, oid, token)
        self.assertEqual((d["total_cents"], d["can_cancel"], d["lines"][0]["offering_status"]), (24000, True, "listed"))
        orders.cancel_order(self.db, oid, token)
        d = orders.order_detail(self.db, oid, token)
        self.assertEqual((d["status"], d["can_cancel"], d["total_cents"]), ("cancelled", False, 0))

    def test_no_cancelling_after_cutoff(self):
        placed = order(self.db, self.week, self.tray, 1)
        self.clock.t = datetime(2026, 12, 12)
        with self.assertRaisesRegex(orders.OrderError, "after the order cutoff"):
            orders.cancel_order(self.db, placed["order_id"], placed["token"])

    def test_cancelled_items_drop_out_of_the_total(self):
        placed = order(self.db, self.week, self.tray, 1)   # below the minimum of 3
        self.clock.t = datetime(2026, 12, 12)
        orders.close_week(self.db, self.week["order_week_id"])
        d = orders.order_detail(self.db, placed["order_id"], placed["token"])
        self.assertEqual((d["lines"][0]["offering_status"], d["total_cents"]), ("cancelled", 0))

    def test_checks_on_what_customers_send(self):
        wid = self.week["order_week_id"]
        line = [dict(offering_id=self.tray["offering_id"], quantity=1)]
        for body, says in [
            (dict(customer_name="A", customer_email="not-an-email", lines=line), "email"),
            (dict(customer_name=" ", customer_email="a@b.co", lines=line), "name"),
            (dict(customer_name="A", customer_email="a@b.co", lines=[]), "empty"),
            (dict(customer_name="A", customer_email="a@b.co", lines=[dict(offering_id=self.tray["offering_id"], quantity=0)]), "quantity"),
            (dict(customer_name="A", customer_email="a@b.co", lines=[dict(offering_id=999, quantity=1)]), "no longer available"),
        ]:
            with self.assertRaisesRegex(orders.OrderError, says):
                orders.place_order(self.db, wid, body)

    def test_same_item_twice_adds_up(self):
        r = orders.place_order(self.db, self.week["order_week_id"], dict(
            customer_name="A", customer_email="a@b.co",
            lines=[dict(offering_id=self.tray["offering_id"], quantity=2), dict(offering_id=self.tray["offering_id"], quantity=1)]))
        self.assertEqual(r["total_cents"], 36000)
        with self.assertRaisesRegex(orders.OrderError, "Only 2"):
            order(self.db, self.week, self.tray, 3)


class DatabaseRules(unittest.TestCase):
    """The rules hold in SQLite too, not only in orders.py."""
    def setUp(self):
        self.db, self.path = scratch_db()

    def test_checks(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE restaurants SET status = 'gone' WHERE restaurant_id = 1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO order_weeks (week_of, order_cutoff) VALUES ('2026-12-14', '2026-12-14T09:00')")

    def test_updated_at_and_rerun(self):
        self.db.execute("UPDATE restaurants SET updated_at = '2000-01-01', status = 'active' WHERE restaurant_id = 1")
        self.db.execute("UPDATE restaurants SET status = 'paused' WHERE restaurant_id = 1")
        self.assertNotEqual(self.db.execute("SELECT updated_at FROM restaurants WHERE restaurant_id = 1").fetchone()[0], "2000-01-01")
        self.db.close()
        import seed_db
        again = seed_db.ensure_db(self.path)   # every start runs this: edits are kept, nothing doubles
        self.assertEqual(again.execute("SELECT status FROM restaurants WHERE restaurant_id = 1").fetchone()[0], "paused")
        self.assertEqual(again.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0], 19)


if __name__ == "__main__":
    unittest.main()
