# KAFE

Weekly bulk food ordering from **locally owned restaurants in Madison, Wisconsin**.

Restaurants post bulk items for the coming week (trays, family meals, meal-prep packs).
Customers such as offices, teams, households and groups order before a weekly cutoff. Each
restaurant then gets one consolidated production sheet, so it cooks in batches it has
committed to in advance.

## How a week works

1. **Open a week.** An admin creates an order week: the Monday of the fulfillment week, plus an order cutoff before it.
2. **Restaurants list offerings.** Each `active` restaurant posts items with:
   - `serves`: people per unit
   - `price_cents`
   - `min_units`: the smallest batch worth cooking
   - `max_units`: kitchen capacity
   - `fulfillment_day`
   - dietary tags
3. **Customers order** until the cutoff. Capacity is enforced, and orders can be cancelled until the cutoff.
4. **Close the week** after the cutoff. Offerings that reached `min_units` are **confirmed**, and the rest are **cancelled**.
5. **Production sheets.** `GET /weeks/{id}/production` gives each restaurant its units, servings, the per-order breakdown, and its payout.

## Restaurant prospects

`data/restaurants.json` holds a first-pass list of 20 locally owned Madison restaurants and caterers, gathered from public sources. They are seeded as `prospect`, so promote one to `active` once it signs on. See [docs/RESTAURANTS.md](docs/RESTAURANTS.md). **None of the entries are verified yet.**

## Customer website

The API also serves the customer website at `/`. It's plain HTML, CSS and JavaScript in `kafe/static/`, so there's no build step.

- **Menu**: this week's offerings grouped by restaurant, with search, a restaurant filter and dietary-tag filters. Each item shows price per serving, the ready day, remaining capacity, and progress toward its kitchen minimum.
- **Cart**: a drawer that's docked beside the menu on wide screens. The cart is saved in the browser.
- **Checkout**: name, email, an optional organization, and an optional delivery address (blank means pickup). No online payment yet.
- **Order page**: each order gets a private link (`/#/order/<id>/<token>`) for viewing or cancelling before the cutoff. "Find my order" lists the orders placed from that browser.

## Run it

```bash
pip install -r requirements.txt
uvicorn kafe.app:app --reload      # site at http://localhost:8000, API docs at /docs
pytest -q
```

To try the site with sample data, run the commands below. The menu items are invented placeholders, not real offerings.

```bash
KAFE_DB=demo.db python -m scripts.demo_seed
KAFE_DB=demo.db uvicorn kafe.app:app
```

The SQLite file defaults to `kafe.db`. Override it with `KAFE_DB=/path/to.db`.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Customer website |
| GET | `/restaurants?status=` | List restaurants |
| POST | `/restaurants/{id}/status/{prospect\|active\|paused}` | Onboard or pause a restaurant |
| GET | `/weeks?open_only=true` | Weeks currently taking orders |
| POST | `/weeks` | Open an order week |
| POST | `/weeks/{id}/offerings` | Restaurant posts a bulk item |
| GET | `/weeks/{id}/menu` | Customer-facing menu with remaining capacity |
| POST | `/weeks/{id}/orders` | Place an order |
| GET | `/orders/{id}?token=` | Order details (token from checkout) |
| POST | `/orders/{id}/cancel?token=` | Cancel an order before the cutoff |
| POST | `/weeks/{id}/close` | Confirm or cancel offerings against their minimums |
| GET | `/weeks/{id}/production` | Per-restaurant production sheets and payouts |

## Not built yet

- Auth and roles (admin, restaurant, customer)
- Payments, with refunds when an item misses its minimum
- Notifications: order confirmations, and production sheets emailed to restaurants
- Delivery and pickup logistics
- Restaurant and admin screens (these are API-only for now)
- Recurring standing orders ("same order every week")
