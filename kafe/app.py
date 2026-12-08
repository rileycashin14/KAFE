"""KAFE API.

Weekly cycle:
  1. Admin opens an order week (fulfillment week + order cutoff).
  2. Active restaurants post bulk offerings for that week (trays, family meals),
     each with a minimum batch size and optional kitchen capacity.
  3. Customers (offices, teams, households, groups) place orders until the cutoff.
  4. After the cutoff the week is closed: offerings that hit their minimum are
     confirmed, the rest are cancelled, and each restaurant gets a production sheet.
"""
import os
import re
import secrets
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db

DATA = Path(__file__).resolve().parent.parent / "data" / "restaurants.json"
STATIC = Path(__file__).resolve().parent / "static"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class WeekIn(BaseModel):
    week_of: date
    order_cutoff: datetime


class OfferingIn(BaseModel):
    restaurant_id: int
    name: str
    description: str = ""
    serves: int = Field(gt=0)
    price_cents: int = Field(gt=0)
    min_units: int = Field(default=1, gt=0)
    max_units: Optional[int] = Field(default=None, gt=0)
    dietary: list[str] = []
    fulfillment_day: date


class LineIn(BaseModel):
    offering_id: int
    quantity: int = Field(gt=0)


class OrderIn(BaseModel):
    customer_name: str
    customer_email: str
    organization: Optional[str] = None
    delivery_address: Optional[str] = None
    lines: list[LineIn] = Field(min_length=1)


def create_app(db_path: Optional[str] = None, now=datetime.now) -> FastAPI:
    conn = db.connect(db_path or os.environ.get("KAFE_DB", "kafe.db"))
    db.seed_restaurants(conn, DATA)
    app = FastAPI(title="KAFE", description="Weekly bulk ordering from locally owned Madison restaurants")

    def row(r):
        return dict(r) if r else None

    def get_week(week_id: int):
        w = conn.execute("SELECT * FROM order_weeks WHERE id=?", (week_id,)).fetchone()
        if not w:
            raise HTTPException(404, "week not found")
        return w

    def units_ordered(offering_id: int) -> int:
        return conn.execute(
            "SELECT COALESCE(SUM(l.quantity),0) FROM order_lines l JOIN orders o ON o.id=l.order_id"
            " WHERE l.offering_id=? AND o.status='placed'", (offering_id,)
        ).fetchone()[0]

    # ---- restaurants ----
    @app.get("/restaurants")
    def list_restaurants(status: Optional[str] = None):
        q, args = "SELECT * FROM restaurants", ()
        if status:
            q, args = q + " WHERE status=?", (status,)
        return [row(r) for r in conn.execute(q + " ORDER BY name", args)]

    @app.post("/restaurants/{rid}/status/{status}")
    def set_restaurant_status(rid: int, status: str):
        if status not in ("prospect", "active", "paused"):
            raise HTTPException(400, "status must be prospect, active or paused")
        cur = conn.execute("UPDATE restaurants SET status=? WHERE id=?", (status, rid))
        conn.commit()
        if not cur.rowcount:
            raise HTTPException(404, "restaurant not found")
        return row(conn.execute("SELECT * FROM restaurants WHERE id=?", (rid,)).fetchone())

    # ---- weeks ----
    @app.post("/weeks", status_code=201)
    def open_week(w: WeekIn):
        if w.week_of.weekday() != 0:
            raise HTTPException(400, "week_of must be a Monday")
        if w.order_cutoff.date() >= w.week_of:
            raise HTTPException(400, "order_cutoff must be before the fulfillment week starts")
        try:
            cur = conn.execute("INSERT INTO order_weeks (week_of, order_cutoff) VALUES (?, ?)",
                               (w.week_of.isoformat(), w.order_cutoff.isoformat()))
        except Exception:
            raise HTTPException(409, "week already exists")
        conn.commit()
        return row(get_week(cur.lastrowid))

    @app.get("/weeks")
    def list_weeks(open_only: bool = False):
        weeks = [row(w) for w in conn.execute("SELECT * FROM order_weeks ORDER BY week_of")]
        for w in weeks:
            w["accepting_orders"] = w["status"] == "open" and now() <= datetime.fromisoformat(w["order_cutoff"])
        return [w for w in weeks if w["accepting_orders"]] if open_only else weeks

    @app.get("/weeks/{week_id}/menu")
    def menu(week_id: int):
        get_week(week_id)
        out = []
        for o in conn.execute(
            "SELECT f.*, r.name AS restaurant FROM offerings f JOIN restaurants r ON r.id=f.restaurant_id"
            " WHERE f.week_id=? AND f.status!='cancelled' ORDER BY r.name, f.name", (week_id,)
        ):
            d = row(o)
            d["units_ordered"] = units_ordered(o["id"])
            d["units_remaining"] = None if o["max_units"] is None else o["max_units"] - d["units_ordered"]
            d["dietary"] = [t for t in o["dietary"].split(",") if t]
            out.append(d)
        return out

    # ---- offerings (restaurant-provided) ----
    @app.post("/weeks/{week_id}/offerings", status_code=201)
    def add_offering(week_id: int, o: OfferingIn):
        w = get_week(week_id)
        if w["status"] != "open":
            raise HTTPException(409, "week is closed")
        r = conn.execute("SELECT status FROM restaurants WHERE id=?", (o.restaurant_id,)).fetchone()
        if not r:
            raise HTTPException(404, "restaurant not found")
        if r["status"] != "active":
            raise HTTPException(409, "restaurant is not active")
        week_of = date.fromisoformat(w["week_of"])
        if not 0 <= (o.fulfillment_day - week_of).days <= 6:
            raise HTTPException(400, "fulfillment_day must fall within the order week")
        if o.max_units is not None and o.max_units < o.min_units:
            raise HTTPException(400, "max_units must be >= min_units")
        cur = conn.execute(
            "INSERT INTO offerings (week_id, restaurant_id, name, description, serves, price_cents,"
            " min_units, max_units, dietary, fulfillment_day) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (week_id, o.restaurant_id, o.name, o.description, o.serves, o.price_cents, o.min_units,
             o.max_units, ",".join(t.strip().lower() for t in o.dietary), o.fulfillment_day.isoformat()),
        )
        conn.commit()
        return row(conn.execute("SELECT * FROM offerings WHERE id=?", (cur.lastrowid,)).fetchone())

    # ---- orders ----
    @app.post("/weeks/{week_id}/orders", status_code=201)
    def place_order(week_id: int, order: OrderIn):
        w = get_week(week_id)
        if w["status"] != "open" or now() > datetime.fromisoformat(w["order_cutoff"]):
            raise HTTPException(409, "ordering for this week is closed")
        if not order.customer_name.strip():
            raise HTTPException(400, "customer_name is required")
        if not EMAIL_RE.match(order.customer_email.strip()):
            raise HTTPException(400, "customer_email is not a valid email address")
        total = 0
        token = secrets.token_urlsafe(16)
        priced = []
        for line in order.lines:
            f = conn.execute("SELECT * FROM offerings WHERE id=? AND week_id=?", (line.offering_id, week_id)).fetchone()
            if not f or f["status"] == "cancelled":
                raise HTTPException(404, f"offering {line.offering_id} not available this week")
            if f["max_units"] is not None:
                same = sum(l.quantity for l in order.lines if l.offering_id == f["id"])
                if units_ordered(f["id"]) + same > f["max_units"]:
                    raise HTTPException(409, f"'{f['name']}' does not have enough capacity left")
            priced.append((line, f["price_cents"]))
            total += line.quantity * f["price_cents"]
        cur = conn.execute(
            "INSERT INTO orders (week_id, customer_name, customer_email, organization, delivery_address,"
            " created_at, token) VALUES (?,?,?,?,?,?,?)",
            (week_id, order.customer_name.strip(), order.customer_email.strip(), order.organization,
             order.delivery_address, now().isoformat(timespec="seconds"), token),
        )
        oid = cur.lastrowid
        conn.executemany(
            "INSERT INTO order_lines (order_id, offering_id, quantity, unit_price_cents) VALUES (?,?,?,?)",
            [(oid, l.offering_id, l.quantity, p) for l, p in priced],
        )
        conn.commit()
        return {"order_id": oid, "total_cents": total, "token": token}

    def get_order(order_id: int, token: str):
        o = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not o or not o["token"] or not secrets.compare_digest(o["token"], token):
            raise HTTPException(404, "order not found")
        return o

    @app.get("/orders/{order_id}")
    def order_detail(order_id: int, token: str):
        o = get_order(order_id, token)
        w = get_week(o["week_id"])
        lines = [row(l) for l in conn.execute(
            "SELECT l.quantity, l.unit_price_cents, f.id AS offering_id, f.name, f.serves, f.fulfillment_day,"
            " f.status AS offering_status, r.name AS restaurant FROM order_lines l"
            " JOIN offerings f ON f.id=l.offering_id JOIN restaurants r ON r.id=f.restaurant_id"
            " WHERE l.order_id=? ORDER BY f.fulfillment_day, r.name", (order_id,))]
        d = {k: o[k] for k in ("id", "week_id", "customer_name", "customer_email", "organization",
                               "delivery_address", "created_at", "status")}
        d.update(week_of=w["week_of"], order_cutoff=w["order_cutoff"], lines=lines,
                 can_cancel=o["status"] == "placed" and now() <= datetime.fromisoformat(w["order_cutoff"]),
                 total_cents=sum(l["quantity"] * l["unit_price_cents"] for l in lines
                                 if l["offering_status"] != "cancelled"))
        return d

    @app.post("/orders/{order_id}/cancel")
    def cancel_order(order_id: int, token: str):
        o = get_order(order_id, token)
        w = get_week(o["week_id"])
        if now() > datetime.fromisoformat(w["order_cutoff"]):
            raise HTTPException(409, "cannot cancel after the order cutoff")
        conn.execute("UPDATE orders SET status='cancelled' WHERE id=?", (order_id,))
        conn.commit()
        return {"order_id": order_id, "status": "cancelled"}

    # ---- close & production ----
    @app.post("/weeks/{week_id}/close")
    def close_week(week_id: int):
        w = get_week(week_id)
        if now() <= datetime.fromisoformat(w["order_cutoff"]):
            raise HTTPException(409, "cannot close before the order cutoff")
        result = {"confirmed": [], "cancelled": []}
        for f in conn.execute("SELECT * FROM offerings WHERE week_id=? AND status='listed'", (week_id,)).fetchall():
            ok = units_ordered(f["id"]) >= f["min_units"]
            conn.execute("UPDATE offerings SET status=? WHERE id=?", ("confirmed" if ok else "cancelled", f["id"]))
            result["confirmed" if ok else "cancelled"].append(f["id"])
        conn.execute("UPDATE order_weeks SET status='closed' WHERE id=?", (week_id,))
        conn.commit()
        return result

    @app.get("/weeks/{week_id}/production")
    def production(week_id: int):
        """Per-restaurant production sheet: what to cook, how much, for whom."""
        get_week(week_id)
        sheets = {}
        for f in conn.execute(
            "SELECT f.*, r.name AS restaurant FROM offerings f JOIN restaurants r ON r.id=f.restaurant_id"
            " WHERE f.week_id=? AND f.status!='cancelled' ORDER BY r.name, f.fulfillment_day", (week_id,)
        ):
            lines = conn.execute(
                "SELECT o.id AS order_id, o.customer_name, o.organization, o.delivery_address, l.quantity"
                " FROM order_lines l JOIN orders o ON o.id=l.order_id"
                " WHERE l.offering_id=? AND o.status='placed' ORDER BY o.id", (f["id"],)
            ).fetchall()
            units = sum(l["quantity"] for l in lines)
            s = sheets.setdefault(f["restaurant_id"], {"restaurant": f["restaurant"], "items": [], "payout_cents": 0})
            s["items"].append({
                "offering_id": f["id"], "name": f["name"], "fulfillment_day": f["fulfillment_day"],
                "status": f["status"], "units": units, "servings": units * f["serves"],
                "min_units": f["min_units"], "meets_minimum": units >= f["min_units"],
                "orders": [row(l) for l in lines],
            })
            s["payout_cents"] += units * f["price_cents"]
        return list(sheets.values())

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def site():
        return FileResponse(STATIC / "index.html")

    return app


app = create_app() if os.environ.get("KAFE_AUTOSTART", "1") == "1" else None
