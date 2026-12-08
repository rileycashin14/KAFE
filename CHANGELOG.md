# Changelog

## 2026.12.08.01
- KAFE now runs like PartyTrail and HoMaR: Python's standard library only, so there's nothing to install (no pip).
  Double-click KAFE.command on the Mac to update it from GitHub, start it and open it in the browser.
- Always on: run `./KAFE.command --always-on` once. KAFE then runs in the background, starts when you sign in, restarts
  if it stops, keeps the Mac awake while plugged in, and is reachable from anywhere over Tailscale on port 10000.
- Check for updates in the top bar (on the Mac and Tailscale devices). It checks GitHub when the page opens and every
  30 minutes while it stays open, and reads Update available when there's something new. Update now backs up the
  database, downloads the update and restarts KAFE; the page reloads by itself.
- Every open page, customers' too, notices when KAFE was updated and offers a Reload.
- Only this Mac and Tailscale devices can manage restaurants, open weeks, add offerings, close a week, see production
  sheets or update. Customers on the Wi-Fi can browse, order and look up their own orders.
- Data now lives in ~/KAFE-data/kafe.db, outside the KAFE folder.
- Tutto Pasta removed from the prospects (closed).
