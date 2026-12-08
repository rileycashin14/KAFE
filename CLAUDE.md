# KAFE (weekly bulk food ordering from locally owned Madison, WI restaurants)

Local web app, built like PartyTrail and HoMaR: Python standard library only (`http.server`, `sqlite3`), one SQLite file as the
only source of truth, vanilla JavaScript. No build step, no third-party packages (no pip). The owner's background is data science:
when you add or change a pattern, say what it is and why in one or two plain sentences, and say what is deliberately not built yet.

## Run, check, release
- Data lives in `~/KAFE-data/kafe.db`; never in the repo. Start: `python3 app/server.py` (`--port` 8780, `--host`, `--data`, `--db`).
- Always-on and Tailscale (like PartyTrail and HoMaR): `kafe_service.py` (LaunchAgent `com.kafe.server`), `KAFE.command --always-on`,
  Tailscale Serve on HTTPS port 10000 (HoMaR has 443, PartyTrail 8443). `docs/INFRASTRUCTURE.md`.
- Updates from the web: Check for updates (top bar) > Update now; `app/update.py` (git pull, database backup to
  `~/KAFE-data/backups/`, restart in place). Only this Mac and Tailscale devices (requests from 127.0.0.1) may start one. The page
  checks when it opens and every 30 minutes; every page notices a new version (`/api/meta`) and offers a reload.
  `check()` reads the newest version from `VERSION` in `origin/main:app/server.py` and what is new from its `CHANGELOG.md`, so bump
  `VERSION` and add the changelog lines with every change worth offering.
- Tests: `python3 run_tests.py` (unittest, scratch databases; `tests/`; add a test with each fix). Demo data (invented menu items):
  `python3 seed_demo.py --db /tmp/kafe-demo.db`, then `python3 app/server.py --db /tmp/kafe-demo.db`; Playwright Chromium for screens.
- Checks: `python3 -m py_compile app/*.py seed_db.py seed_demo.py kafe_service.py`, `node --check app/static/*.js`.
- Before delivering a UI change: screenshots on a desktop (1440 x 900) and a phone (390 x 844).
- Numbers are YYYY.MM.DD.RR (`VERSION` in `app/server.py`). Add lines to the top of `CHANGELOG.md`.
- The owner is the only developer: always merge to `main` (a session working on its own branch pushes that branch and `main`).
  Push every commit at once; say plainly if a push fails.

## Layout
- `schema.sql`: tables, a view (`v_offering_units`), triggers. `seed_db.py`: creates the schema, adds `updated_at` triggers,
  `sync_restaurants` (adds missing prospects from `data/restaurants.json`, never overwrites or removes). Runs on every start.
- `app/orders.py`: the rules (weeks, offerings, orders, closing a week, production sheets). No HTTP; tests call it directly.
  `orders.OrderError(message, status)`: the message is a sentence for the screen.
- `app/update.py`: updates from the web. `app/server.py`: handlers, route tables `GET`/`POST` (regex -> handler(db, body, *groups);
  `query(body)` reads the query string; `@local_only` for this Mac and Tailscale only), `Handler`, `main()`. Writes run under
  `WRITE_LOCK` in one transaction.
- `app/static/`: `index.html`, `app.js` (the customer site: menu, cart, checkout, order page, find my order; the update button),
  `styles.css`. Every value from the API is escaped (`esc()`) before it goes into HTML.
- `data/restaurants.json` and `docs/RESTAURANTS.md`: the restaurant prospects (unverified until checked with each restaurant).

## Naming and schema
- Order week > Offering (a restaurant's bulk item for that week) > Order > Order line. Tables plural, every table has an integer
  `<singular>_id` key, `created_at`, `updated_at` (trigger). Enforce rules in SQLite (CHECK, foreign keys, triggers), not only in code.
  Never a list in a text column (dietary tags are rows in `offering_tags`). Workflow states the code acts on are a CHECK.
- Customers see an order only with its secret token (the link from checkout); a wrong token reads as not found.

## Not built yet
Payments and refunds, e-mail, restaurant and owner screens (the owner's actions are API-only, from this Mac or Tailscale),
a public link for customers without Tailscale or the Wi-Fi (Tailscale Funnel), nightly backups.
