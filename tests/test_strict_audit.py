"""Strict pre-public adversarial security & regression tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer

import app
import git_sync


class TestStrictAuditSecurityAndFixes(unittest.TestCase):
    def _start_server(self, projects_dir: Path, force_remote: bool = False):
        handler = app.make_handler(projects_dir)
        if force_remote:
            class RemoteHandler(handler):
                def _is_local_client(self) -> bool:
                    return False
            cls = RemoteHandler
        else:
            cls = handler
        srv = ThreadingHTTPServer(("127.0.0.1", 0), cls)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        return srv, f"http://127.0.0.1:{port}"

    def _req(self, url: str, method: str = "GET", body: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_remote_blocked_on_all_project_management_posts(self):
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            (pdir / "demo").mkdir()
            (pdir / "demo" / "main.tex").write_text("hi", encoding="utf-8")
            srv, base = self._start_server(pdir, force_remote=True)
            try:
                for ep, payload in (
                    ("/api/projects/sample", {"name": "evil"}),
                    ("/api/projects/create", {"name": "evil", "template": "article"}),
                    ("/api/projects/duplicate", {"source": "demo", "name": "evil"}),
                    ("/api/projects/pin", {"name": "demo", "pinned": True}),
                    ("/api/projects/archive", {"name": "demo", "archived": True}),
                    ("/api/projects/delete", {"name": "demo"}),
                ):
                    code, _ = self._req(base + ep, "POST", payload)
                    self.assertEqual(code, 403, f"Expected 403 for remote POST {ep}, got {code}")
                self.assertTrue((pdir / "demo").is_dir())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_remote_blocked_on_status_and_last_fix(self):
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            (pdir / "demo").mkdir()
            srv, base = self._start_server(pdir, force_remote=True)
            try:
                for ep in ("/api/project/demo/status", "/api/project/demo/last-fix"):
                    code, _ = self._req(base + ep)
                    self.assertEqual(code, 403, f"Expected 403 for remote GET {ep}")
            finally:
                srv.shutdown()
                srv.server_close()

    def test_live_presence_and_collab_endpoints_work(self):
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            (pdir / "demo").mkdir()
            (pdir / "demo" / "main.tex").write_text("hello", encoding="utf-8")
            srv, base = self._start_server(pdir, force_remote=False)
            try:
                code, res = self._req(
                    base + "/api/project/demo/presence",
                    "POST",
                    {"client_id": "u1", "author": "Pradip", "color": "#22c55e", "file": "main.tex"},
                )
                self.assertEqual(code, 200)
                self.assertTrue(any(u.get("author") == "Pradip" for u in res["users"]))
                code2, res2 = self._req(base + "/api/project/demo/collab")
                self.assertEqual(code2, 200)
                self.assertTrue(any(u.get("author") == "Pradip" for u in res2["presence"]))
            finally:
                srv.shutdown()
                srv.server_close()

    def test_null_byte_rejected_everywhere(self):
        with self.assertRaises(ValueError):
            app.assert_not_reserved("main.tex\x00.txt")
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                app.safe_join(Path(td), "main.tex\x00.txt")
            (Path(td) / ".git").mkdir()
            res = git_sync.resolve_conflict(Path(td), "a.tex\x00.txt", "ours")
            self.assertFalse(res["ok"])

    def test_broken_symlink_does_not_crash_tree_summary_or_search(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "main.tex").write_text("hello world", encoding="utf-8")
            (p / "broken.tex").symlink_to(p / "does_not_exist.tex")
            tree = app.list_tree(p)
            self.assertEqual([e["name"] for e in tree], ["main.tex"])
            summ = app.project_summary(p)
            self.assertEqual(summ["file_count"], 1)
            hits = app.search_project(p, "hello")
            self.assertEqual(len(hits), 1)

    def test_export_zip_skips_symlinks(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "main.tex").write_text("ok", encoding="utf-8")
            (p / "leak.txt").symlink_to("/etc/passwd")
            zbytes = app.export_zip_bytes(p)
            import io
            with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
                names = zf.namelist()
            self.assertIn("main.tex", names)
            self.assertNotIn("leak.txt", names)

    def test_latexmk_cmd_has_no_double_dash_and_guards_leading_dash(self):
        cmd = app.build_latexmk_cmd("pdflatex", Path("/tmp/b"), "main.tex")
        self.assertNotIn("--", cmd)
        self.assertEqual(cmd[-1], "main.tex")
        cmd2 = app.build_latexmk_cmd("pdflatex", Path("/tmp/b"), "-bad.tex")
        self.assertNotIn("--", cmd2)
        self.assertEqual(cmd2[-1], "./-bad.tex")

    def test_openai_compat_rejects_file_scheme(self):
        res = app._call_llm_provider("openai_compat", "m", "hi", api_url="file:///etc/passwd", api_key="k")
        self.assertFalse(res["ok"])

    def test_collab_server_mjs_syntax_and_token_guard(self):
        src = Path("collab/server.mjs").read_text(encoding="utf-8")
        self.assertIn("Share token is required", src)
        if shutil.which("node"):
            r = subprocess.run(["node", "--check", "collab/server.mjs"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
