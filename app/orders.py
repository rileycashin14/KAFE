"""KAFE's rules: order weeks, restaurant offerings, customer orders, closing a week and the production sheets. No HTTP here;
server.py calls these and the tests call them directly.

The weekly cycle:
  1. The owner opens an order week (the Monday of the fulfillment week, and an order cutoff before it).
  2. Active restaurants list bulk offerings for that week, each with a minimum batch (min_units) and an optional capacity.
  3. Customers order until the cutoff, and may cancel until then.
  4. After the cutoff the week is closed: offerings that reached min_units are confirmed, the rest cancelled.
  5. Each restaurant gets a production sheet: units, servings, who ordered, and its payout.
Not built yet: payments and refunds, e-mail, restaurant logins (restaurants' changes go through the owner for now).
"""
import re
import secrets
from datetime import date, datetime

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def now():
    """The current time; tests replace this to move the clock."""
    return datetime.now()


class OrderError(Exception):
    """A rule was broken; the message is a sentence for the screen. status is the HTTP status the server sends."""
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def one(db, sql, args=()):
    r = db.execute(sql, args).fetchone()
    return dict(r) if r else None


def parse_date(value, what):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise OrderError(f"{what} is not a date (YYYY-MM-DD).")


def parse_datetime(value, what):
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        raise OrderError(f"{what} is not a date and time (YYYY-MM-DDTHH:MM).")


def whole(value, what, minimum=1, optional=False):
    if optional and value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, str)) or not str(value).strip().isdigit() or int(value) < minimum:
        raise OrderError(f"{what} must be a whole number of at least {minimum}.")
    return int(value)


def text(value, what, required=True):
    value = (value or "").strip() if isinstance(value, str) or value is None else None
    if value is None:
        raise OrderError(f"{what} must be text.")
    if required and not value:
        raise OrderError(f"{what} is required.")
    return value or None


# ---------- restaurants ----------

def list_restaurants(db, status=None):
    if status:
        return rows(db, "SELECT * FROM restaurants WHERE status = ? ORDER BY name", (status,))
    return rows(db, "SELECT * FROM restaurants ORDER BY name")


def set_restaurant_status(db, restaurant_id, status):
    if status not in ("prospect", "active", "paused"):
        raise OrderError("Status must be prospect, active or paused.")
    if not db.execute("UPDATE restaurants SET status = ? WHERE restaurant_id = ?", (status, restaurant_id)).rowcount:
        raise OrderError("No such restaurant.", 404)
    return one(db, "SELECT * FROM restaurants WHERE restaurant_id = ?", (restaurant_id,))


# ---------- weeks ----------

def get_week(db, order_week_id):
    w = one(db, "SELECT * FROM order_weeks WHERE order_week_id = ?", (order_week_id,))
    if not w:
        raise OrderError("No such order week.", 404)
    return w


def accepting_orders(week):
    return week["status"] == "open" and now() <= datetime.fromisoformat(week["order_cutoff"])


def open_week(db, week_of, order_cutoff):
    week_of = parse_date(week_of, "The week")
    cutoff = parse_datetime(order_cutoff, "The order cutoff")
    if week_of.weekday() != 0:
        raise OrderError("The week must start on a Monday.")
    if cutoff.date() >= week_of:
        raise OrderError("The order cutoff must be before the week starts.")
    if db.execute("SELECT 1 FROM order_weeks WHERE week_of = ?", (week_of.isoformat(),)).fetchone():
        raise OrderError("That week is already open.", 409)
    cur = db.execute("INSERT INTO order_weeks (week_of, order_cutoff) VALUES (?, ?)",
                     (week_of.isoformat(), cutoff.isoformat(timespec="minutes")))
    return get_week(db, cur.lastrowid)


def list_weeks(db, open_only=False):
    weeks = rows(db, "SELECT * FROM order_weeks ORDER BY week_of")
    for w in weeks:
        w["accepting_orders"] = accepting_orders(w)
    return [w for w in weeks if w["accepting_orders"]] if open_only else weeks


def tags_for(db, offering_id):
    return [r[0] for r in db.execute("SELECT tag FROM offering_tags WHERE offering_id = ? ORDER BY tag", (offering_id,))]


def menu(db, order_week_id):
    """The customer's menu: every offering not cancelled, with units ordered so far and units left."""
    get_week(db, order_week_id)
    items = rows(db, """SELECT f.*, r.name AS restaurant, u.units_ordered,
                               CASE WHEN f.max_units IS NULL THEN NULL ELSE f.max_units - u.units_ordered END AS units_remaining
                        FROM offerings f JOIN restaurants r USING (restaurant_id) JOIN v_offering_units u USING (offering_id)
                        WHERE f.order_week_id = ? AND f.status <> 'cancelled'
                        ORDER BY r.name, f.name""", (order_week_id,))
    for item in items:
        item["dietary"] = tags_for(db, item["offering_id"])
    return items


# ---------- offerings (restaurant-provided) ----------

def add_offering(db, order_week_id, body):
    week = get_week(db, order_week_id)
    if week["status"] != "open":
        raise OrderError("That week is closed.", 409)
    restaurant_id = whole(body.get("restaurant_id"), "Restaurant")
    r = one(db, "SELECT status FROM restaurants WHERE restaurant_id = ?", (restaurant_id,))
    if not r:
        raise OrderError("No such restaurant.", 404)
    if r["status"] != "active":
        raise OrderError("Only active restaurants can list offerings. Mark the restaurant active first.", 409)
    min_units = whole(body.get("min_units", 1), "The minimum batch")
    max_units = whole(body.get("max_units"), "The capacity", optional=True)
    if max_units is not None and max_units < min_units:
        raise OrderError("The capacity must be at least the minimum batch.")
    day = parse_date(body.get("fulfillment_day"), "The ready day")
    if not 0 <= (day - date.fromisoformat(week["week_of"])).days <= 6:
        raise OrderError("The ready day must fall within the order week.")
    cur = db.execute("""INSERT INTO offerings (order_week_id, restaurant_id, name, description, serves, price_cents,
                                               min_units, max_units, fulfillment_day)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                     (order_week_id, restaurant_id, text(body.get("name"), "The name"),
                      text(body.get("description"), "The description", required=False) or "",
                      whole(body.get("serves"), "Serves"), whole(body.get("price_cents"), "The price"),
                      min_units, max_units, day.isoformat()))
    for tag in sorted({t.strip().lower() for t in body.get("dietary") or [] if isinstance(t, str) and t.strip()}):
        db.execute("INSERT INTO offering_tags (offering_id, tag) VALUES (?, ?)", (cur.lastrowid, tag))
    item = one(db, "SELECT * FROM offerings WHERE offering_id = ?", (cur.lastrowid,))
    item["dietary"] = tags_for(db, cur.lastrowid)
    return item


# ---------- orders ----------

def place_order(db, order_week_id, body):
    week = get_week(db, order_week_id)
    if not accepting_orders(week):
        raise OrderError("Ordering for this week has closed.", 409)
    name = text(body.get("customer_name"), "Your name")
    email = text(body.get("customer_email"), "Your email")
    if not EMAIL.match(email):
        raise OrderError("That email address does not look right. Check it and try again.")
    lines = body.get("lines")
    if not isinstance(lines, list) or not lines:
        raise OrderError("Your cart is empty.")
    wanted = {}   # offering_id -> quantity (the same item twice adds up)
    for line in lines:
        if not isinstance(line, dict):
            raise OrderError("That order was not readable.")
        oid = whole(line.get("offering_id"), "The item")
        wanted[oid] = wanted.get(oid, 0) + whole(line.get("quantity"), "The quantity")
    priced = []
    for oid, qty in wanted.items():
        f = one(db, """SELECT f.*, u.units_ordered FROM offerings f JOIN v_offering_units u USING (offering_id)
                       WHERE f.offering_id = ? AND f.order_week_id = ?""", (oid, order_week_id))
        if not f or f["status"] == "cancelled":
            raise OrderError("One of the items in your cart is no longer available this week. Remove it and try again.", 404)
        if f["max_units"] is not None and f["units_ordered"] + qty > f["max_units"]:
            left = f["max_units"] - f["units_ordered"]
            raise OrderError(f"Only {left} of '{f['name']}' left this week. Lower the quantity and try again.", 409)
        priced.append((oid, qty, f["price_cents"]))
    token = secrets.token_urlsafe(16)
    cur = db.execute("""INSERT INTO orders (order_week_id, customer_name, customer_email, organization, delivery_address, token)
                        VALUES (?, ?, ?, ?, ?, ?)""",
                     (order_week_id, name, email, text(body.get("organization"), "Organization", required=False),
                      text(body.get("delivery_address"), "Delivery address", required=False), token))
    db.executemany("INSERT INTO order_lines (order_id, offering_id, quantity, unit_price_cents) VALUES (?, ?, ?, ?)",
                   [(cur.lastrowid, oid, qty, price) for oid, qty, price in priced])
    return {"order_id": cur.lastrowid, "token": token, "total_cents": sum(q * p for _, q, p in priced)}


def get_order(db, order_id, token):
    """An order, only with its secret token (from the customer's order link); a wrong token reads as not found."""
    o = one(db, "SELECT * FROM orders WHERE order_id = ?", (order_id,))
    if not o or not token or not secrets.compare_digest(o["token"], str(token)):
        raise OrderError("Order not found. Check that you used the full link from your confirmation.", 404)
    return o


def order_detail(db, order_id, token):
    o = get_order(db, order_id, token)
    week = get_week(db, o["order_week_id"])
    lines = rows(db, """SELECT l.quantity, l.unit_price_cents, f.offering_id, f.name, f.serves, f.fulfillment_day,
                               f.status AS offering_status, r.name AS restaurant
                        FROM order_lines l JOIN offerings f USING (offering_id) JOIN restaurants r USING (restaurant_id)
                        WHERE l.order_id = ? ORDER BY f.fulfillment_day, r.name""", (order_id,))
    out = {k: o[k] for k in ("order_id", "order_week_id", "customer_name", "customer_email", "organization",
                             "delivery_address", "created_at", "status")}
    out.update(week_of=week["week_of"], order_cutoff=week["order_cutoff"], lines=lines,
               can_cancel=o["status"] == "placed" and now() <= datetime.fromisoformat(week["order_cutoff"]),
               total_cents=0 if o["status"] == "cancelled" else
               sum(l["quantity"] * l["unit_price_cents"] for l in lines if l["offering_status"] != "cancelled"))
    return out


def cancel_order(db, order_id, token):
    o = get_order(db, order_id, token)
    week = get_week(db, o["order_week_id"])
    if now() > datetime.fromisoformat(week["order_cutoff"]):
        raise OrderError("Orders can't be cancelled after the order cutoff.", 409)
    db.execute("UPDATE orders SET status = 'cancelled' WHERE order_id = ?", (order_id,))
    return {"order_id": order_id, "status": "cancelled"}


# ---------- closing a week, production sheets ----------

def close_week(db, order_week_id):
    week = get_week(db, order_week_id)
    if now() <= datetime.fromisoformat(week["order_cutoff"]):
        raise OrderError("A week can be closed only after its order cutoff.", 409)
    result = {"confirmed": [], "cancelled": []}
    for f in rows(db, """SELECT f.offering_id, f.min_units, u.units_ordered FROM offerings f JOIN v_offering_units u USING (offering_id)
                         WHERE f.order_week_id = ? AND f.status = 'listed'""", (order_week_id,)):
        status = "confirmed" if f["units_ordered"] >= f["min_units"] else "cancelled"
        db.execute("UPDATE offerings SET status = ? WHERE offering_id = ?", (status, f["offering_id"]))
        result[status].append(f["offering_id"])
    db.execute("UPDATE order_weeks SET status = 'closed' WHERE order_week_id = ?", (order_week_id,))
    return result


def production(db, order_week_id):
    """One sheet per restaurant: what to cook, how much, for whom, and its payout."""
    get_week(db, order_week_id)
    sheets = {}
    for f in rows(db, """SELECT f.*, r.name AS restaurant FROM offerings f JOIN restaurants r USING (restaurant_id)
                         WHERE f.order_week_id = ? AND f.status <> 'cancelled' ORDER BY r.name, f.fulfillment_day""",
                  (order_week_id,)):
        orders = rows(db, """SELECT o.order_id, o.customer_name, o.organization, o.delivery_address, l.quantity
                             FROM order_lines l JOIN orders o USING (order_id)
                             WHERE l.offering_id = ? AND o.status = 'placed' ORDER BY o.order_id""", (f["offering_id"],))
        units = sum(o["quantity"] for o in orders)
        sheet = sheets.setdefault(f["restaurant_id"], {"restaurant": f["restaurant"], "items": [], "payout_cents": 0})
        sheet["items"].append({"offering_id": f["offering_id"], "name": f["name"], "fulfillment_day": f["fulfillment_day"],
                               "status": f["status"], "units": units, "servings": units * f["serves"],
                               "min_units": f["min_units"], "meets_minimum": units >= f["min_units"], "orders": orders})
        sheet["payout_cents"] += units * f["price_cents"]
    return list(sheets.values())
