"""The server over real HTTP: the site and its files, the customer API, and what only this Mac and Tailscale may do."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

from helpers import CUTOFF, WEEK_OF, Clock, scratch_db

import server  # noqa: E402


class ServerTest(unittest.TestCase):
    def setUp(self):
        db, path = scratch_db()
        db.close()
        mock.patch.object(server, "DB_PATH", path).start()
        self.addCleanup(mock.patch.stopall)
        Clock.start(self)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def call(self, path, body=None):
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_site_and_files(self):
        for path, kind in (("/", "text/html"), ("/static/app.js", "javascript"), ("/static/styles.css", "text/css")):
            with urllib.request.urlopen(self.base + path) as r:
                self.assertIn(kind, r.headers["Content-Type"])
                self.assertEqual(r.headers["Cache-Control"], "no-cache")
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(self.base + "/static/../server.py")

    def test_meta_has_version_and_boot(self):
        status, meta = self.call("/api/meta")
        self.assertEqual((meta["version"], meta["boot"], meta["can_update"]), (server.VERSION, server.BOOT_ID, True))

    def test_order_over_http(self):
        status, week = self.call("/api/weeks", dict(week_of=WEEK_OF, order_cutoff=CUTOFF))
        self.assertEqual(status, 201)
        self.call("/api/restaurants/1/status/active", {})
        status, item = self.call(f"/api/weeks/{week['order_week_id']}/offerings", dict(
            restaurant_id=1, name="Tray", serves=10, price_cents=9000, min_units=2, fulfillment_day="2026-12-15"))
        self.assertEqual(status, 201)
        status, placed = self.call(f"/api/weeks/{week['order_week_id']}/orders", dict(
            customer_name="A", customer_email="a@b.co", lines=[dict(offering_id=item["offering_id"], quantity=1)]))
        self.assertEqual((status, placed["total_cents"]), (201, 9000))
        status, detail = self.call(f"/api/orders/{placed['order_id']}?token={placed['token']}")
        self.assertEqual(detail["lines"][0]["name"], "Tray")
        status, err = self.call(f"/api/orders/{placed['order_id']}?token=nope")
        self.assertEqual(status, 404)
        self.assertIn("full link", err["error"])

    def test_owner_actions_refuse_the_wifi(self):
        with mock.patch.object(server.Handler, "local", return_value=False):
            self.assertEqual(self.call("/api/restaurants")[0], 403)
            self.assertEqual(self.call("/api/weeks", dict(week_of=WEEK_OF, order_cutoff=CUTOFF))[0], 403)
            self.assertEqual(self.call("/api/update/check")[0], 403)
            self.assertEqual(self.call("/api/update", {})[0], 403)
            self.assertFalse(self.call("/api/meta")[1]["can_update"])
            self.assertEqual(self.call("/api/weeks?open_only=1")[0], 200)   # customers may still order

    def test_unreadable_request(self):
        req = urllib.request.Request(self.base + "/api/weeks/1/orders", data=b"[1,2]", headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        self.assertEqual(e.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
