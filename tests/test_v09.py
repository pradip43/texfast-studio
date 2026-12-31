import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docker_sandbox
import team_ai_proxy


class TestV09ProxyAndSandbox(unittest.TestCase):
    def test_proxy_status_never_leaks_api_key(self):
        with patch.dict(os.environ, {
            "TEXFAST_AI_API_KEY": "sk-secret-do-not-leak",
            "TEXFAST_AI_MODEL": "gpt-4o-mini",
            "TEXFAST_AI_DAILY_LIMIT": "5",
        }, clear=False):
            st = team_ai_proxy.get_public_status("user_alpha")
            self.assertTrue(st["enabled"])
            self.assertNotIn("sk-secret", str(st))
            self.assertNotIn("api_key", st)
            self.assertEqual(st["daily_limit"], 5)

    def test_proxy_daily_quota_and_rollover(self):
        q = team_ai_proxy.DailyQuotaTracker()
        ok1, rem1 = q.consume("alice", limit=2, today="2026-12-29")
        ok2, rem2 = q.consume("alice", limit=2, today="2026-12-29")
        ok3, rem3 = q.consume("alice", limit=2, today="2026-12-29")
        self.assertEqual((ok1, rem1), (True, 1))
        self.assertEqual((ok2, rem2), (True, 0))
        self.assertEqual((ok3, rem3), (False, 0))
        # Different user still has quota
        ok_bob, _ = q.consume("bob", limit=2, today="2026-12-29")
        self.assertTrue(ok_bob)
        # Next UTC day resets quota
        ok_next, rem_next = q.consume("alice", limit=2, today="2026-12-30")
        self.assertEqual((ok_next, rem_next), (True, 1))

    def test_docker_sandbox_enforces_isolation_flags(self):
        cmd = docker_sandbox.build_sandboxed_compile_cmd(
            Path("/tmp/fake_build"), "main.tex", engine="lualatex"
        )
        joined = " ".join(cmd)
        self.assertIn("--rm", cmd)
        self.assertIn("--network=none", cmd)
        self.assertIn("--read-only", cmd)
        self.assertIn("--cap-drop=ALL", cmd)
        self.assertIn("--security-opt=no-new-privileges", cmd)
        self.assertIn("--memory=512m", cmd)
        self.assertIn("--cpus=1.0", cmd)
        self.assertIn("--pids-limit=64", cmd)
        self.assertIn("--user=1000:1000", cmd)
        self.assertIn("-no-shell-escape", cmd)
        self.assertIn("--safer", joined)


if __name__ == "__main__":
    unittest.main()
