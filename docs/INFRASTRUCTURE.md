# KAFE infrastructure: how it runs, and how to reach it

KAFE runs on the Mac, set up the same way as PartyTrail and HoMaR: a background service that is always on, and Tailscale for
HTTPS from anywhere. Phones on the home Wi-Fi can order without Tailscale.

| Piece | What it is | Where |
|---|---|---|
| Always-on | A macOS **LaunchAgent** (`com.kafe.server`): launchd starts KAFE when you sign in to the Mac and starts it again if it stops. No Terminal window needed. | `kafe_service.py install` writes `~/Library/LaunchAgents/com.kafe.server.plist` |
| Stay awake | While always-on KAFE runs, it asks macOS not to sleep while the Mac is plugged in (`caffeinate -is -w <pid>`). | `keep_awake()` in `app/server.py` |
| From anywhere | **Tailscale Serve** answers `https://<mac>.<tailnet>.ts.net:10000` with a real certificate and passes each request to KAFE at `127.0.0.1:8780`. Port **10000** because HoMaR has 443 and PartyTrail 8443 on the same Mac. | `kafe_service.py tailscale`; the name is saved in `~/KAFE-data/tailscale-name` |
| Same Wi-Fi | `http://<mac>.local:8780/` for customers' phones. The owner's actions and updates answer only the Mac and Tailscale devices. | always on (the server listens on `0.0.0.0`) |

### One-time setup
1. Get KAFE into your home folder (once):
   `cd ~ && git clone https://github.com/rileycashin14/KAFE.git KAFE`
2. In Terminal: `cd ~/KAFE && ./KAFE.command --always-on`
3. Open the `https://...ts.net:10000` address it prints, on any device with Tailscale on. On a phone: Share > Add to Home Screen.

Tailscale is already installed and signed in for HoMaR and PartyTrail, so step 2 only adds port 10000.

### Updates from the web
**Check for updates** in the top bar asks GitHub for a newer KAFE. It also checks quietly when the page opens and every 30 minutes
while it stays open; the button then reads **Update available**. **Update now** downloads it (`git pull`), copies the database to
`~/KAFE-data/backups/kafe-before-update-<version>-<date>.db` (the 10 newest are kept) and restarts KAFE in place; the page waits and
reloads. Works from the Mac and from any device on your Tailscale; customers on the Wi-Fi don't see the button. Any other page that
is open when KAFE updates shows "KAFE was just updated" with a Reload button.

To go back to the database from before an update: `python3 ~/KAFE/kafe_service.py stop`, copy the backup over
`~/KAFE-data/kafe.db`, then `python3 ~/KAFE/kafe_service.py start`.

### Everyday commands
| Do this | Command |
|---|---|
| Update KAFE | Check for updates > Update now in the app, or `~/KAFE/KAFE.command` |
| What is on | `python3 ~/KAFE/kafe_service.py status` |
| Restart KAFE | `python3 ~/KAFE/kafe_service.py restart` |
| Turn always-on off | `~/KAFE/KAFE.command --no-always-on` |
| Stop sharing on Tailscale | `tailscale serve --https=10000 off` (not `tailscale serve reset`: that also stops sharing HoMaR and PartyTrail) |
| See everything Tailscale shares | `tailscale serve status` |

### When something is off
- A device cannot open the `ts.net:10000` address: is Tailscale on (on it and the Mac)? Is the Mac awake? `kafe_service.py status`.
- Status says "not running": read `~/KAFE-data/logs/service.log` (launchd tries again every 30 seconds).
- "Something is already running on port 8780": another app uses that port. Close it, or run `python3 app/server.py --port 8781`.
- Tailscale setup says it is waiting: approve the `https://login.tailscale.com/...` link it prints, then run
  `~/KAFE/KAFE.command --always-on` again.

### Not built yet
- Nightly backups of `kafe.db`.
- A public link for customers who are not on your Wi-Fi and have no Tailscale (Tailscale Funnel would make it public: it needs
  payments, sign-in and abuse protection first).
