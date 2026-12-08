#!/usr/bin/env python3
"""KAFE server: python3 app/server.py [--port 8780] [--host 0.0.0.0] [--data ~/KAFE-data] [--db file].

The customer site is http://<computer>:<port>/ (on the same Wi-Fi, or over Tailscale). The owner's actions (restaurants,
weeks, offerings, closing a week, production sheets, updates) answer only this Mac and Tailscale devices.
Standard library only. Each request opens its own SQLite connection; changes run one at a time under WRITE_LOCK.
"""
import argparse
import json
import mimetypes
import os
import re
import sqlite3
import subprocess
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STATIC = os.path.join(HERE, "static")
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import orders  # noqa: E402
import seed_db  # noqa: E402
import update  # noqa: E402

DB_PATH = None
DATA_DIR = os.path.expanduser("~/KAFE-data")
PORT = 8780
HTTPS_PORT = 10000   # Tailscale Serve port (kafe_service.py); HoMaR has 443, PartyTrail 8443
WRITE_LOCK = threading.Lock()
VERSION = "2026.12.08.01"
BOOT_ID = f"{os.getpid()}-{os.urandom(4).hex()}"   # changes at every start, so a page can tell the server restarted


def tailscale_url():
    """https://<this-mac>.<tailnet>.ts.net:10000 once kafe_service.py tailscale has shared KAFE, else None."""
    try:
        with open(os.path.join(DATA_DIR, "tailscale-name")) as f:
            name = f.read().strip()
    except OSError:
        return None
    return f"https://{name}:{HTTPS_PORT}" if name else None


def keep_awake():
    """Always-on (kafe_service.py sets KAFE_CAFFEINATE=1): ask macOS not to sleep while this server runs and the Mac is
    plugged in. `caffeinate -w <pid>` holds that request until this process ends, so a stop or crash lets the Mac sleep again."""
    if os.environ.get("KAFE_CAFFEINATE") == "1" and os.path.exists("/usr/bin/caffeinate") and os.environ.get("KAFE_CAFFEINATED") != str(os.getpid()):
        os.environ["KAFE_CAFFEINATED"] = str(os.getpid())   # an update restarts in place (same pid): one caffeinate is enough
        try:
            subprocess.Popen(["/usr/bin/caffeinate", "-is", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


def restart_server():
    """Start this same program again in place (same window or service, same options), so the new code runs. Waits for any
    change under way to finish first, and none starts after it."""
    WRITE_LOCK.acquire()
    os.execv(sys.executable, [sys.executable] + sys.argv)


# ---------- Handlers ----------
# Each handler takes (db, body, *groups from the route's pattern) and returns JSON-able data. body is the POSTed JSON (empty
# for GET), plus "_path": the request's full path, for reading the query string with query(). Handlers stay thin: the rules
# live in orders.py, which the tests call directly.

def query(body):
    """The query string's values: q = query(body); q("token") is the first value of ?token=..., else None (or a default)."""
    q = parse_qs(urlparse(body["_path"]).query)
    return lambda key, default=None: q.get(key, [default])[0]


def with_request(fn):
    """Mark a handler that gets the request instead of a database: Check for updates and Update now, which wait on the
    network and must not hold a database transaction open."""
    fn.with_request = True
    return fn


def local_only(fn):
    """Mark a handler only this Mac and Tailscale devices may call (requests from 127.0.0.1), never customers on the Wi-Fi."""
    fn.local_only = True
    return fn


def get_meta(db, body):
    """What every page needs once: the version and boot id (the Handler adds can_update for this Mac and Tailscale)."""
    return dict(version=VERSION, boot=BOOT_ID, tailscale_url=tailscale_url())


# ---------- Updates from the web (app/update.py): only this Mac and Tailscale devices ----------

@with_request
def get_update_check(req, body):
    req.need_local()
    return update.check(VERSION, query(body)("force") == "1")


@with_request
def post_update(req, body):
    req.need_local()
    dest = update.apply(DB_PATH, DATA_DIR, VERSION)
    threading.Timer(1.0, restart_server).start()   # answer first, then restart
    return dict(ok=True, restarting=True, boot=BOOT_ID, backup=dest)


# ---------- Customer site: menu, orders ----------

def get_weeks(db, body):
    return orders.list_weeks(db, open_only=query(body)("open_only") in ("1", "true"))


def get_menu(db, body, week_id):
    return orders.menu(db, int(week_id))


def post_order(db, body, week_id):
    return orders.place_order(db, int(week_id), body)


def get_order(db, body, order_id):
    return orders.order_detail(db, int(order_id), query(body)("token"))


def post_cancel(db, body, order_id):
    return orders.cancel_order(db, int(order_id), query(body)("token") or body.get("token"))


# ---------- Owner: restaurants, weeks, offerings, production (this Mac and Tailscale only) ----------

@local_only
def get_restaurants(db, body):
    return orders.list_restaurants(db, query(body)("status"))


@local_only
def post_restaurant_status(db, body, restaurant_id, status):
    return orders.set_restaurant_status(db, int(restaurant_id), status)


@local_only
def post_week(db, body):
    return orders.open_week(db, body.get("week_of"), body.get("order_cutoff"))


@local_only
def post_offering(db, body, week_id):
    return orders.add_offering(db, int(week_id), body)


@local_only
def post_close(db, body, week_id):
    return orders.close_week(db, int(week_id))


@local_only
def get_production(db, body, week_id):
    return orders.production(db, int(week_id))


GET = [
    (r"/api/meta", get_meta),
    (r"/api/update/check", get_update_check),
    (r"/api/weeks", get_weeks),
    (r"/api/weeks/(\d+)/menu", get_menu),
    (r"/api/orders/(\d+)", get_order),
    (r"/api/restaurants", get_restaurants),
    (r"/api/weeks/(\d+)/production", get_production),
]

POST = [
    (r"/api/update", post_update),
    (r"/api/weeks/(\d+)/orders", post_order),
    (r"/api/orders/(\d+)/cancel", post_cancel),
    (r"/api/restaurants/(\d+)/status/(\w+)", post_restaurant_status),
    (r"/api/weeks", post_week),
    (r"/api/weeks/(\d+)/offerings", post_offering),
    (r"/api/weeks/(\d+)/close", post_close),
]


class Handler(BaseHTTPRequestHandler):
    server_version = "KAFE"

    def log_message(self, fmt, *args):  # quiet: pages checking for updates would flood the terminal
        pass

    def local(self):
        """True for this Mac, and for devices on Tailscale: Tailscale Serve passes their requests on from 127.0.0.1.
        Customers' phones on the Wi-Fi come from their own address."""
        return self.client_address[0] in ("127.0.0.1", "::1")

    def need_local(self):
        if not self.local():
            raise orders.OrderError("Updates can be started on the Mac that runs KAFE, or from a device on your Tailscale.", 403)

    def send_json(self, data, status=200):
        raw = json.dumps(data, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def route(self, table, write):
        path = urlparse(self.path).path.rstrip("/") or "/"
        for pattern, fn in table:
            mt = re.fullmatch(pattern, path)
            if not mt:
                continue
            body = {}
            if write:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1_000_000:
                    return self.send_json(dict(error="That is too big to send."), 413)
                try:
                    body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                except ValueError:
                    return self.send_json(dict(error="That request was not readable."), 400)
                if not isinstance(body, dict):
                    return self.send_json(dict(error="That request was not readable."), 400)
            if getattr(fn, "local_only", False) and not self.local():
                return self.send_json(dict(error="This opens on the Mac that runs KAFE, or on a device on your Tailscale."), 403)
            body["_path"] = self.path
            if getattr(fn, "with_request", False):   # no database transaction: an update waits on the network
                try:
                    return self.send_json(fn(self, body, *mt.groups()))
                except orders.OrderError as e:
                    return self.send_json(dict(error=str(e)), e.status)
                except update.UpdateError as e:
                    return self.send_json(dict(error=str(e)), 400)
            db = seed_db.connect(DB_PATH)
            try:
                if write:
                    with WRITE_LOCK, db:
                        data = fn(db, body, *mt.groups())
                else:
                    data = fn(db, body, *mt.groups())
                if fn is get_meta:
                    data["can_update"] = self.local()
                return self.send_json(data, 201 if write and fn in (post_order, post_week, post_offering) else 200)
            except orders.OrderError as e:
                return self.send_json(dict(error=str(e)), e.status)
            except sqlite3.IntegrityError as e:
                return self.send_json(dict(error=f"That was not saved: {e}"), 400)
            except (KeyError, ValueError, TypeError) as e:
                traceback.print_exc()
                return self.send_json(dict(error=f"That did not work: {e}"), 400)
            finally:
                db.close()
        return self.send_json(dict(error="Not found."), 404) if path.startswith("/api/") else self.static(path)

    def static(self, path):
        name = "index.html" if path in ("/", "/index.html") else path.lstrip("/").removeprefix("static/")
        full = os.path.realpath(os.path.join(STATIC, name))
        if not full.startswith(os.path.realpath(STATIC) + os.sep) or not os.path.isfile(full):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        with open(full, "rb") as f:
            raw = f.read()
        self.send_response(200)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache")   # after an update, pages get the new files at once
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.route(GET, False)

    def do_POST(self):
        self.route(POST, True)


def main(argv=None):
    global DB_PATH, DATA_DIR, PORT
    ap = argparse.ArgumentParser(description="KAFE server")
    ap.add_argument("--port", type=int, default=8780)
    ap.add_argument("--host", default="0.0.0.0", help="0.0.0.0 lets phones on the same Wi-Fi order; 127.0.0.1 keeps it on this computer")
    ap.add_argument("--data", default=os.path.expanduser("~/KAFE-data"))
    ap.add_argument("--db", help="database file (default <data>/kafe.db)")
    a = ap.parse_args(argv)
    DATA_DIR = a.data
    DB_PATH = a.db or os.path.join(a.data, "kafe.db")
    PORT = a.port
    seed_db.ensure_db(DB_PATH).close()
    keep_awake()
    httpd = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"KAFE {VERSION}")
    print(f"  On this Mac: http://localhost:{a.port}/")
    if tailscale_url():
        print(f"  Anywhere:    {tailscale_url()}/  (devices with Tailscale on)")
    print(f"  Database:    {DB_PATH}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
