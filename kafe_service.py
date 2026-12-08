#!/usr/bin/env python3
"""Keep KAFE always on and reach it from anywhere with Tailscale (docs/INFRASTRUCTURE.md). macOS only.

    python3 kafe_service.py install     turn always-on on: KAFE starts when you sign in to the Mac, restarts if it
                                              stops, and keeps the Mac awake while it is plugged in
    python3 kafe_service.py uninstall   turn always-on off (KAFE then runs only while a KAFE.command window is open)
    python3 kafe_service.py start|stop|restart|status
    python3 kafe_service.py tailscale   share KAFE over HTTPS on your private Tailscale network and save its address

KAFE.command calls these for you (--always-on, --no-always-on, and stop/start around every update).

How it works (the pattern, the same as PartyTrail's and HoMaR's): macOS runs background programs through launchd. A "LaunchAgent" is a small
settings file in ~/Library/LaunchAgents that tells launchd what to run while you are signed in: run at sign-in, run again if it
stops. KAFE's is com.kafe.server. Tailscale Serve answers https://<this-mac>.<tailnet>.ts.net:10000 with a real
certificate and passes each request to KAFE at 127.0.0.1:8780 (a reverse proxy). Port 10000, because HoMaR
already uses 443 and PartyTrail 8443 on the same Mac: one Tailscale name, one HTTPS port per app.

KAFE still listens on the home Wi-Fi too (0.0.0.0), so phones there can order without Tailscale.
Not built yet: nightly backups, and a public link for customers without Tailscale (Tailscale Funnel); see docs/INFRASTRUCTURE.md.
Python standard library only.
"""
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
DATA = os.path.abspath(os.path.expanduser(os.environ.get("KAFE_DATA") or "~/KAFE-data"))
PORT = 8780
HTTPS_PORT = 10000   # Tailscale Serve allows 443, 8443 and 10000; HoMaR has 443, PartyTrail 8443
AGENTS = os.path.expanduser("~/Library/LaunchAgents")
SERVER = "com.kafe.server"
LOG_LIMIT = 5 * 1024 * 1024   # the service log is started fresh past 5 MB (one older copy kept), so it cannot balloon
PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"   # launchd starts programs with a bare PATH
TAILSCALE_APP = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"


def plist_path():
    return os.path.join(AGENTS, SERVER + ".plist")


def domain():
    return f"gui/{os.getuid()}"


def launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def python():
    """The python3 that runs this script, as a full path (launchd does not search PATH the way Terminal does)."""
    return os.path.realpath(sys.executable)


def installed():
    return os.path.exists(plist_path())


def roll_log(path):
    if os.path.exists(path) and os.path.getsize(path) > LOG_LIMIT:
        os.replace(path, path + ".old")


def agent_spec():
    logs = os.path.join(DATA, "logs")
    return {
        "Label": SERVER,
        "ProgramArguments": [python(), os.path.join(HERE, "app", "server.py"),
                             "--data", DATA, "--host", "0.0.0.0", "--port", str(PORT)],
        "WorkingDirectory": HERE,
        "EnvironmentVariables": {"PATH": PATH, "KAFE_CAFFEINATE": "1"},   # the server keeps the Mac awake while it runs
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 30,   # restart if it stops, at most every 30 seconds
        "StandardOutPath": os.path.join(logs, "service.log"), "StandardErrorPath": os.path.join(logs, "service.log"),
    }


def write_agent():
    os.makedirs(AGENTS, exist_ok=True)
    os.makedirs(os.path.join(DATA, "logs"), exist_ok=True)
    with open(plist_path(), "wb") as f:
        plistlib.dump(agent_spec(), f)
    roll_log(os.path.join(DATA, "logs", "service.log"))


def load():
    launchctl("bootout", f"{domain()}/{SERVER}")   # a no-op when it is not loaded
    r = launchctl("bootstrap", domain(), plist_path())
    if r.returncode:
        raise SystemExit(f"macOS would not start {SERVER}: {(r.stderr or r.stdout).strip()}")


def running():
    r = launchctl("print", f"{domain()}/{SERVER}")
    return r.returncode == 0 and "state = running" in r.stdout


def cmd_install():
    write_agent()
    load()
    print("Always-on is on: KAFE starts when you sign in to this Mac and restarts if it stops.")


def cmd_uninstall():
    launchctl("bootout", f"{domain()}/{SERVER}")
    if installed():
        os.remove(plist_path())
    print("Always-on is off. Start KAFE with ~/KAFE/KAFE.command (it runs while that window is open).")


def cmd_start():
    if not installed():
        raise SystemExit("Always-on is not set up. Turn it on with: ~/KAFE/KAFE.command --always-on")
    write_agent()   # picks up a moved python3 or KAFE folder
    load()


def cmd_stop():
    launchctl("bootout", f"{domain()}/{SERVER}")


def tailscale_cli():
    return shutil.which("tailscale") or (TAILSCALE_APP if os.path.exists(TAILSCALE_APP) else None)


def tailscale_name(cli):
    r = subprocess.run([cli, "status", "--json"], capture_output=True, text=True, timeout=30)
    if r.returncode:
        return None, (r.stderr or r.stdout).strip()
    st = json.loads(r.stdout or "{}")
    if st.get("BackendState") != "Running":
        return None, "Tailscale is not signed in and connected. Open the Tailscale app, sign in, and turn it on."
    return (st.get("Self") or {}).get("DNSName", "").rstrip(".") or None, "no Tailscale name for this Mac (turn on MagicDNS)"


def tailscale_url(name):
    return f"https://{name}:{HTTPS_PORT}"


def cmd_tailscale():
    cli = tailscale_cli()
    if not cli:
        raise SystemExit("Tailscale is not installed. Install it from https://tailscale.com/download/mac, sign in, then run this again.")
    name, why = tailscale_name(cli)
    if not name:
        raise SystemExit(why)
    # "tailscale serve" waits without ending when Serve is not yet allowed on the tailnet: it prints a link to approve it.
    # Its output is read as it comes and it is stopped after 25 seconds, so the link is shown instead of a hang.
    p = subprocess.Popen([cli, "serve", "--bg", f"--https={HTTPS_PORT}", f"http://127.0.0.1:{PORT}"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = []
    reader = threading.Thread(target=lambda: [lines.append(x) for x in p.stdout], daemon=True)
    reader.start()
    end = time.time() + 25
    while p.poll() is None and time.time() < end:
        time.sleep(0.5)
    if p.poll() is None:
        p.kill()
        reader.join(2)
        out = "".join(lines)
        link = re.search(r"https://login\.tailscale\.com/\S+", out)
        raise SystemExit("Tailscale is waiting for you to allow sharing (Serve) for this Mac" + (f":\n  open {link.group(0)}\n" if link else ".\n") +
                         "Approve it there (and turn on HTTPS Certificates if asked), then run: ~/KAFE/KAFE.command --always-on\n" +
                         (out.strip() if out.strip() and not link else ""))
    reader.join(2)
    if p.returncode:
        raise SystemExit("Tailscale could not share KAFE yet:\n" + "".join(lines).strip() +
                         "\nIf it mentions HTTPS certificates, turn them on at https://login.tailscale.com/admin/dns, then run this again.")
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "tailscale-name"), "w") as f:
        f.write(name + "\n")
    print(f"KAFE is shared on your private Tailscale network: {tailscale_url(name)}")
    print("It stays shared after a restart. Only devices signed in to your Tailscale account can open it.")


def cmd_status():
    print("Always-on:", ("on and running" if running() else "on but not running (see ~/KAFE-data/logs/service.log)") if installed() else "off")
    try:
        print("Anywhere (Tailscale):", tailscale_url(open(os.path.join(DATA, "tailscale-name")).read().strip()))
    except OSError:
        print("Anywhere (Tailscale): not set up")


def main():
    if sys.platform != "darwin":
        raise SystemExit("kafe_service.py sets up macOS background services; run it on the Mac.")
    what = sys.argv[1] if len(sys.argv) > 1 else "status"
    cmds = {"install": cmd_install, "uninstall": cmd_uninstall, "start": cmd_start, "stop": cmd_stop,
            "restart": cmd_start, "status": cmd_status, "tailscale": cmd_tailscale}
    if what not in cmds:
        raise SystemExit(__doc__)
    cmds[what]()


if __name__ == "__main__":
    main()
