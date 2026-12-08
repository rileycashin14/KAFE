"""Updates from the web (app/update.py): a scratch 'GitHub' (a bare git folder) and a clone of it, no internet needed."""
import os
import sqlite3
import subprocess
import tempfile
import unittest
from unittest import mock

from helpers import scratch_db

import server  # noqa: E402  (helpers put app/ on the path)
import update  # noqa: E402


def run(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t"})


def write(folder, version, notes):
    os.makedirs(os.path.join(folder, "app"), exist_ok=True)
    with open(os.path.join(folder, "app", "server.py"), "w") as f:
        f.write(f'VERSION = "{version}"\n')
    with open(os.path.join(folder, "CHANGELOG.md"), "w") as f:
        f.write("# Changelog\n\n" + "".join(f"## {v}\n- {n}\n\n" for v, n in notes))


class UpdateTest(unittest.TestCase):
    def setUp(self):
        top = tempfile.mkdtemp(prefix="kafe-update-")
        self.origin, self.dev, self.mac = (os.path.join(top, x) for x in ("origin.git", "dev", "mac"))
        run("git", "init", "-q", "--bare", "-b", "main", self.origin, cwd=top)
        run("git", "clone", "-q", self.origin, self.dev, cwd=top)
        run("git", "checkout", "-q", "-b", "main", cwd=self.dev)
        write(self.dev, "2026.12.01.01", [("2026.12.01.01", "First")])
        run("git", "add", "-A", cwd=self.dev)
        run("git", "commit", "-q", "-m", "one", cwd=self.dev)
        run("git", "push", "-q", "origin", "main", cwd=self.dev)
        run("git", "clone", "-q", self.origin, self.mac, cwd=top)
        self.patch = mock.patch.object(update, "ROOT", self.mac)
        self.patch.start()
        mock.patch.object(update, "START_HEAD", update.head_commit()).start()
        update.CACHE.update(at=0, data=None)
        self.addCleanup(mock.patch.stopall)

    def publish(self, version, note):
        write(self.dev, version, [(version, note), ("2026.12.01.01", "First")])
        run("git", "commit", "-qam", version, cwd=self.dev)
        run("git", "push", "-q", "origin", "main", cwd=self.dev)

    def test_nothing_new(self):
        info = update.check("2026.12.01.01", force=True)
        self.assertTrue(info["supported"])
        self.assertFalse(info["available"])

    def test_newer_on_github_then_update(self):
        self.publish("2026.12.01.02", "Updates from the web")
        info = update.check("2026.12.01.01", force=True)
        self.assertTrue(info["available"])
        self.assertEqual(info["latest"], "2026.12.01.02")
        self.assertEqual(info["behind"], 1)
        self.assertEqual(info["new"], [{"version": "2026.12.01.02", "notes": ["Updates from the web"]}])
        db, path = scratch_db()
        db.close()
        data = os.path.dirname(path)
        dest = update.apply(path, data, "2026.12.01.01")
        with open(os.path.join(self.mac, "app", "server.py")) as f:
            self.assertIn("2026.12.01.02", f.read())                  # the new code is in place
        con = sqlite3.connect(dest)                                     # and the backup is a whole database
        self.assertGreater(con.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0], 0)
        con.close()
        # pulled but not restarted yet: still offered, so the restart is not forgotten
        self.assertTrue(update.check("2026.12.01.01", force=True)["waiting"])

    def test_check_is_cached_unless_forced(self):
        update.check("2026.12.01.01", force=True)
        self.publish("2026.12.01.02", "Later")
        self.assertFalse(update.check("2026.12.01.01")["available"])
        self.assertTrue(update.check("2026.12.01.01", force=True)["available"])

    def test_not_a_clone(self):
        with mock.patch.object(update, "ROOT", tempfile.mkdtemp()):
            self.assertFalse(update.check("2026.12.01.01", force=True)["supported"])
            with self.assertRaises(update.UpdateError):
                update.apply("x.db", "x", "2026.12.01.01")


class WhoMayUpdate(unittest.TestCase):
    def handler(self, ip):
        h = server.Handler.__new__(server.Handler)
        h.client_address = (ip, 50000)
        return h

    def test_this_mac_and_tailscale_may_wifi_customers_may_not(self):
        self.assertTrue(self.handler("127.0.0.1").local())   # this Mac, and Tailscale Serve
        self.assertTrue(self.handler("::1").local())
        with self.assertRaises(server.orders.OrderError):
            self.handler("192.168.1.23").need_local()        # a customer's phone on the Wi-Fi

    def test_version_numbers(self):
        self.assertGreater(update.version_key("2026.12.01.10"), update.version_key("2026.12.01.9"))
        self.assertEqual(update.version_in('x = 1\nVERSION = "2026.12.01.02"\n'), "2026.12.01.02")


if __name__ == "__main__":
    unittest.main()
