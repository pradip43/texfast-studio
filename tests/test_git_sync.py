from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import git_sync


class TestGitSync(unittest.TestCase):
    def test_remote_url_validation(self):
        self.assertEqual(
            git_sync._validate_remote_url("https://github.com/team/magazine.git"),
            "https://github.com/team/magazine.git",
        )
        self.assertEqual(
            git_sync._validate_remote_url("git@github.com:team/magazine.git"),
            "git@github.com:team/magazine.git",
        )
        for bad in ("", "file:///etc/passwd", "--upload-pack=evil", "http://insecure.example/repo.git"):
            with self.assertRaises(ValueError):
                git_sync._validate_remote_url(bad)

    def test_suggest_repo_name(self):
        self.assertEqual(git_sync.suggest_repo_name("https://github.com/team/symmetry-2026.git"), "symmetry-2026")
        self.assertEqual(git_sync.suggest_repo_name("git@github.com:org/issue_17.git"), "issue_17")
        self.assertEqual(git_sync.suggest_repo_name("https://github.com/team/paper/"), "paper")

    def test_resolve_conflict_text_strategies(self):
        sample = (
            "\\section{Intro}\n"
            "<<<<<<< HEAD\n"
            "Version from Alice.\n"
            "=======\n"
            "Version from Bob.\n"
            ">>>>>>> origin/main\n"
            "End.\n"
        )
        ours, n1 = git_sync.resolve_conflict_text(sample, "ours")
        self.assertEqual(n1, 1)
        self.assertIn("Version from Alice.", ours)
        self.assertNotIn("Version from Bob.", ours)
        self.assertNotIn("<<<<<<<", ours)

        theirs, n2 = git_sync.resolve_conflict_text(sample, "theirs")
        self.assertEqual(n2, 1)
        self.assertIn("Version from Bob.", theirs)
        self.assertNotIn("Version from Alice.", theirs)

        both, n3 = git_sync.resolve_conflict_text(sample, "both")
        self.assertEqual(n3, 1)
        self.assertIn("Version from Alice.\nVersion from Bob.", both)
        self.assertNotIn(">>>>>>>", both)

        with self.assertRaises(ValueError):
            git_sync.resolve_conflict_text(sample, "invalid")

    def test_resolve_conflict_blocks_traversal(self):
        if not git_sync.git_available():
            self.skipTest("git not installed")
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            git_sync.init_repo(proj)
            res = git_sync.resolve_conflict(proj, "../etc/passwd", "ours")
            self.assertFalse(res["ok"])
            self.assertIn("Invalid", res["error"])

    def test_init_commit_and_history_local(self):
        if not git_sync.git_available():
            self.skipTest("git not installed")
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\nHello\n\\end{document}\n", encoding="utf-8")
            st0 = git_sync.status(proj)
            self.assertFalse(st0["is_repo"])
            r_init = git_sync.init_repo(proj)
            self.assertTrue(r_init["ok"])
            self.assertTrue((proj / ".gitignore").is_file())
            self.assertIn(".collab/", (proj / ".gitignore").read_text(encoding="utf-8"))
            r_com = git_sync.commit(proj, "Initial draft", author_name="Pradip", author_email="pradip@example.org", push=False)
            self.assertTrue(r_com["ok"])
            self.assertTrue(r_com["committed"])
            hist = git_sync.history(proj, limit=5)
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["author"], "Pradip")
            self.assertEqual(hist[0]["message"], "Initial draft")


    def test_git_env_disables_terminal_prompt(self):
        env = git_sync._git_env()
        self.assertEqual(env.get("GIT_TERMINAL_PROMPT"), "0")

    def test_friendly_git_error(self):
        msg = git_sync._friendly_git_error("fatal: could not read Username for 'https://github.com'")
        self.assertIn("Connect GitHub", msg)
        self.assertIn("not found", git_sync._friendly_git_error("ERROR: Repository not found.").lower())

    def test_token_save_status_clear_isolated(self):
        import os
        with tempfile.TemporaryDirectory() as td:
            old_home = os.environ.get("HOME")
            os.environ["HOME"] = td
            try:
                r = git_sync.save_token("ghp_1234567890abcdef")
                self.assertTrue(r["ok"])
                self.assertNotIn("ghp_1234567890abcdef", str(r))
                st = git_sync.auth_status()
                self.assertTrue(st["connected"])
                self.assertEqual(st["method"], "saved_token")
                self.assertNotIn("ghp_1234567890abcdef", str(st))
                tf = git_sync._token_file()
                self.assertEqual(tf.stat().st_mode & 0o777, 0o600)
                c = git_sync.clear_token()
                self.assertFalse(c["connected"])
                self.assertFalse(tf.exists())
            finally:
                if old_home is not None:
                    os.environ["HOME"] = old_home

if __name__ == "__main__":
    unittest.main()
