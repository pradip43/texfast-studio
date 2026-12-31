from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib import request, error

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app
import collab_store
import git_sync


class TestV16Fixes(unittest.TestCase):
    def test_no_nonexistent_js_helpers(self):
        js = (Path(__file__).resolve().parent.parent / "static" / "studio.js").read_text(encoding="utf-8")
        self.assertNotIn("renderHighlight(", js)
        self.assertNotIn("jumpToLine(", js)
        self.assertNotIn("saveCurrentFile(", js)
        self.assertIn("base_version", js)
        self.assertIn("bufKey(", js)

    def test_file_key_no_collision(self):
        self.assertNotEqual(collab_store._file_key("a/b.tex"), collab_store._file_key("a__b.tex"))

    def test_concurrent_comment_resolves_and_shares(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            ids = [collab_store.add_comment(proj, "main.tex", i + 1, f"c{i}")["id"] for i in range(40)]

            def resolve_one(cid):
                return collab_store.set_comment_resolved(proj, cid, True)

            def make_share(i):
                return collab_store.create_share_link(proj, "editor", f"s{i}")

            with ThreadPoolExecutor(max_workers=12) as ex:
                res = list(ex.map(resolve_one, ids))
                shares = list(ex.map(make_share, range(30)))

            self.assertEqual(sum(1 for r in res if r and r["resolved"]), 40)
            self.assertEqual(len(collab_store.list_share_links(proj)), 30)
            self.assertEqual(len(shares), 30)

    def test_symlink_bypass_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            git_cfg = proj / ".git" / "config"
            git_cfg.parent.mkdir(parents=True)
            git_cfg.write_text("[core]\n", encoding="utf-8")
            link = proj / "innocent.tex"
            link.symlink_to(git_cfg)
            with self.assertRaises(ValueError):
                app.assert_resolved_not_reserved(proj, link)

    def test_git_pull_uses_no_rebase(self):
        gs = (Path(__file__).resolve().parent.parent / "git_sync.py").read_text(encoding="utf-8")
        self.assertIn("--no-rebase", gs)

    def test_live_http_security_archive_and_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            proj = pdir / "demo"
            proj.mkdir()
            (proj / "main.tex").write_text("\\documentclass{article}\\begin{document}v1\\end{document}\n", encoding="utf-8")

            handler = app.make_handler(pdir)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"

                # 1. Foreign Host rejected (403)
                req = request.Request(f"{base}/api/projects", headers={"Host": "evil.example"})
                with self.assertRaises(error.HTTPError) as cm:
                    request.urlopen(req)
                self.assertEqual(cm.exception.code, 403)

                # 2. Foreign Origin POST rejected (403)
                req = request.Request(
                    f"{base}/api/projects/create",
                    data=b'{"name":"hack"}',
                    headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
                    method="POST",
                )
                with self.assertRaises(error.HTTPError) as cm:
                    request.urlopen(req)
                self.assertEqual(cm.exception.code, 403)

                # 3. Archive round-trip visible in /api/projects
                req = request.Request(
                    f"{base}/api/projects/archive",
                    data=b'{"name":"demo","archived":true}',
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)
                with request.urlopen(f"{base}/api/projects") as resp:
                    data = json.loads(resp.read())
                self.assertTrue(data["details"][0]["archived"])

                # 4. Delete path "." returns 400 (not 500)
                req = request.Request(
                    f"{base}/api/project/demo/delete",
                    data=b'{"path":"."}',
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(error.HTTPError) as cm:
                    request.urlopen(req)
                self.assertEqual(cm.exception.code, 400)

                # 5. Malformed JSON returns 400 (not 500)
                req = request.Request(
                    f"{base}/api/projects/create",
                    data=b"{bad json",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(error.HTTPError) as cm:
                    request.urlopen(req)
                self.assertEqual(cm.exception.code, 400)

                # 6. Optimistic concurrency: stale base_version returns 409
                with request.urlopen(f"{base}/api/project/demo/file?path=main.tex") as resp:
                    f1 = json.loads(resp.read())
                v1 = f1["version"]
                # First save succeeds
                req = request.Request(
                    f"{base}/api/project/demo/file",
                    data=json.dumps({"path": "main.tex", "content": "v2", "base_version": v1}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)
                    s1 = json.loads(resp.read())
                self.assertIn("version", s1)
                v2 = s1["version"]
                # Second save with updated v2 MUST succeed (no false 409!)
                req_ok = request.Request(
                    f"{base}/api/project/demo/file",
                    data=json.dumps({"path": "main.tex", "content": "v3", "base_version": v2}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with request.urlopen(req_ok) as resp:
                    self.assertEqual(resp.status, 200)
                # Save with stale v1 returns 409
                req = request.Request(
                    f"{base}/api/project/demo/file",
                    data=json.dumps({"path": "main.tex", "content": "stale", "base_version": v1}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(error.HTTPError) as cm:
                    request.urlopen(req)
                self.assertEqual(cm.exception.code, 409)
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
