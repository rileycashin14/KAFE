"""Updates from the web: Check for updates and Update now, the same as PartyTrail's and HoMaR's.

KAFE runs from a git clone (~/KAFE). `check()` asks GitHub whether `main` has newer commits and reads the newer
version number and changelog from there; `apply()` pulls them, copies the database to <data>/backups/ first, and the server then
restarts itself in place (`os.execv`: same process, same window or background service, same options), so the new code runs and
`seed_db.ensure_db` brings the database up to date on start. Only this Mac and devices on Tailscale may start an update (server.py
checks that the request comes from 127.0.0.1, which Tailscale Serve's requests do); customers' phones on the Wi-Fi may not.
Not built yet: going back to an earlier version from the app (the backup is there to copy back by hand; see docs/INFRASTRUCTURE.md).
"""
import os
import re
import sqlite3
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = {"at": 0, "data": None}
KEEP_BACKUPS = 10


def git(*args, timeout=60):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}   # never wait for a password in the background
    r = subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True, timeout=timeout, env=env)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def is_clone():
    return os.path.isdir(os.path.join(ROOT, ".git"))


def head_commit():
    try:
        rc, out = git("rev-parse", "HEAD", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.strip() if not rc else None


START_HEAD = head_commit() if is_clone() else None   # the code this server is running


def version_key(v):
    """YYYY.MM.VV.RR as four numbers, for comparing."""
    parts = [int(x) for x in re.findall(r"\d+", v or "")][:4]
    return tuple(parts + [0] * (4 - len(parts)))


def version_in(server_py):
    m = re.search(r'^VERSION = "([\d.]+)"', server_py or "", re.M)
    return m.group(1) if m else None


def whats_new(changelog, current):
    """The changelog sections newer than the version running now, newest first."""
    out = []
    for block in re.split(r"\n(?=## \d{4}\.\d{2}\.\d{2})", changelog or ""):
        m = re.match(r"## (\d{4}\.\d{2}\.\d{2}(?:\.\d{2})?)", block)
        if m and version_key(m.group(1)) > version_key(current):
            out.append({"version": m.group(1), "notes": [l[2:].strip() for l in block.splitlines() if l.startswith("- ")]})
    return out


def check(current, force=False):
    """Is a newer KAFE on GitHub, or newer code already in the folder? Asks GitHub at most every 10 minutes."""
    if not is_clone():
        return {"supported": False, "current": current, "reason": "KAFE is not running from a git copy, so it cannot update itself."}
    if CACHE["data"] and time.time() - CACHE["at"] < 600 and not force:
        return CACHE["data"]
    try:
        rc, out = git("fetch", "--quiet", "origin", "main")
        if rc:
            return {"supported": True, "current": current, "available": False, "error": "Could not reach GitHub: " + out.strip()[-300:]}
        rc, behind = git("rev-list", "--count", "HEAD..origin/main")
        _, server_py = git("show", "origin/main:app/server.py")
        _, log = git("show", "origin/main:CHANGELOG.md")
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"supported": True, "current": current, "available": False, "error": str(e)}
    now = head_commit()
    data = {"supported": True, "current": current, "latest": version_in(server_py) or current,
            "behind": int(behind.strip() or 0) if not rc else 0,
            "waiting": bool(START_HEAD and now and now != START_HEAD)}   # pulled by hand, not started yet
    data["available"] = data["behind"] > 0 or data["waiting"]
    data["new"] = whats_new(log, current) if data["available"] else []
    CACHE.update(at=time.time(), data=data)
    return data


def backup(db_path, data_dir, version):
    """A copy of the database before the new code first opens it. SQLite's own backup, so a write under way cannot be caught half-way."""
    folder = os.path.join(data_dir, "backups")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"kafe-before-update-{version}-{time.strftime('%Y%m%d-%H%M%S')}.db")
    src, out = sqlite3.connect(db_path), sqlite3.connect(dest)
    try:
        src.backup(out)
    finally:
        src.close()
        out.close()
    old = sorted(f for f in os.listdir(folder) if f.startswith("kafe-before-update-"))
    for f in old[:-KEEP_BACKUPS]:
        os.remove(os.path.join(folder, f))
    return dest


class UpdateError(Exception):
    pass


def apply(db_path, data_dir, current):
    """Pull the new code and back up the database. The caller restarts the server afterwards."""
    if not is_clone():
        raise UpdateError("KAFE is not running from a git copy, so it cannot update itself. Run KAFE.command instead.")
    rc, out = git("pull", "--ff-only", "origin", "main", timeout=180)
    if rc:
        raise UpdateError("The update could not be downloaded, so nothing changed. " + out.strip()[-400:])
    dest = backup(db_path, data_dir, current)
    CACHE.update(at=0, data=None)
    return dest
