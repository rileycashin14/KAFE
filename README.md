# KAFE

Weekly bulk food ordering from **locally owned restaurants in Madison, Wisconsin**.

Restaurants post bulk items for the coming week (trays, family meals, meal-prep packs). Customers such as offices, teams,
households and groups order before a weekly cutoff. Each restaurant then gets one consolidated production sheet, so it
cooks in batches it has committed to in advance.

## Start

Needs only Python 3.9+, which comes with macOS. There's nothing to install and no build step.

- **On a Mac:** double-click `KAFE.command`. It updates KAFE from GitHub, starts it and opens http://localhost:8780/.
- **Always on, and from anywhere over Tailscale** (`https://<mac>.<tailnet>.ts.net:10000`): run `./KAFE.command --always-on` once.
  See `docs/INFRASTRUCTURE.md`.
- **By hand:** `python3 app/server.py` (options: `--port`, `--host`, `--data`, `--db`).
- **Data:** `~/KAFE-data/kafe.db`, created on first start.
- **Updates:** **Check for updates** in the top bar, then **Update now** (from the Mac or a device on Tailscale). Open pages check
  for updates on their own every 30 minutes.

To try the site with sample data, run the two commands below. The menu items are invented placeholders, not real offerings.

```bash
python3 seed_demo.py --db /tmp/kafe-demo.db
```

```bash
python3 app/server.py --db /tmp/kafe-demo.db
```

## How a week works

1. **Open a week.** The owner creates an order week: the Monday of the fulfillment week, plus an order cutoff before it.
2. **Restaurants list offerings.** Each `active` restaurant posts items with how many people each serves, a price, a minimum
   batch worth cooking, its kitchen capacity, the day it's ready and dietary tags.
3. **Customers order** on the website until the cutoff. Capacity is enforced, and orders can be cancelled until the cutoff.
4. **Close the week** after the cutoff. Offerings that reached their minimum are **confirmed**, and the rest are **cancelled**.
5. **Production sheets.** Each restaurant gets its units, servings, the per-order breakdown and its payout.

## Customer website

- **Menu:** this week's offerings grouped by restaurant, with search, a restaurant filter and dietary-tag filters. Each item
  shows price per serving, the ready day, remaining capacity and progress toward its kitchen minimum.
- **Cart:** a drawer that's docked beside the menu on wide screens, saved in the browser.
- **Checkout:** name, email, an optional organization and an optional delivery address (blank means pickup). No online payment yet.
- **Order page:** each order gets a private link (`/#/order/<id>/<token>`) for viewing or cancelling before the cutoff.
  "Find my order" lists the orders placed from that browser.

## Restaurant prospects

`data/restaurants.json` holds a first-pass list of 19 locally owned Madison restaurants and caterers, gathered from public
sources. They're added as `prospect`; mark one `active` once it signs on. See [docs/RESTAURANTS.md](docs/RESTAURANTS.md).
**None of the entries are verified yet.**

## API

Customer routes answer anyone who can reach KAFE. Owner routes answer only the Mac and Tailscale devices.

| Who | Method | Path | Purpose |
|---|---|---|---|
| Anyone | GET | `/api/meta` | Version (and whether this device may update) |
| Anyone | GET | `/api/weeks?open_only=1` | Weeks taking orders |
| Anyone | GET | `/api/weeks/{id}/menu` | Menu with remaining capacity |
| Anyone | POST | `/api/weeks/{id}/orders` | Place an order |
| Anyone | GET | `/api/orders/{id}?token=` | Order details (token from checkout) |
| Anyone | POST | `/api/orders/{id}/cancel?token=` | Cancel before the cutoff |
| Owner | GET | `/api/restaurants?status=` | List restaurants |
| Owner | POST | `/api/restaurants/{id}/status/{prospect\|active\|paused}` | Onboard or pause a restaurant |
| Owner | POST | `/api/weeks` | Open an order week |
| Owner | POST | `/api/weeks/{id}/offerings` | Add a restaurant's bulk item |
| Owner | POST | `/api/weeks/{id}/close` | Confirm or cancel offerings against their minimums |
| Owner | GET | `/api/weeks/{id}/production` | Per-restaurant production sheets and payouts |
| Owner | GET/POST | `/api/update/check`, `/api/update` | Check for updates, Update now |

## Tests

```bash
python3 run_tests.py
```

See `CLAUDE.md` for how the code is laid out and the rules it follows, and `CHANGELOG.md` for what changed.

## Not built yet

- Payments, with refunds when an item misses its minimum
- Email: order confirmations, and production sheets sent to restaurants
- Restaurant and owner screens (the owner's actions are API-only for now)
- A public link for customers who aren't on your Wi-Fi or Tailscale
- Delivery and pickup logistics, recurring weekly orders, nightly backups
