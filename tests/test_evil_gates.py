"""Adversarial 'Evil Gates 1-7' test suite (read-only tests against existing code)."""
from __future__ import annotations

import concurrent.futures
import json
from pathlib import Path
import re
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer

import app
from texdiag import log_explainer, quickfix, static_checker


class TestEvilGates(unittest.TestCase):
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

    def _raw_post(self, url: str, body: bytes, content_type: str = "application/json"):
        req = urllib.request.Request(url, data=body, headers={"Content-Type": content_type}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", errors="replace")

    # Gate 1: Malformed HTTP & non-dict JSON bodies must return 4xx, never 500
    def test_gate1_malformed_json_bodies_return_400(self):
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            (pdir / "demo").mkdir()
            (pdir / "demo" / "main.tex").write_text("ok", encoding="utf-8")
            srv, base = self._start_server(pdir)
            try:
                for raw in (b"[]", b'"hello"', b"123", b"null", b"{broken json"):
                    code, _ = self._raw_post(base + "/api/project/demo/file", raw)
                    self.assertGreaterEqual(code, 400, f"Expected 4xx for {raw!r}, got {code}")
                    self.assertLess(code, 500, f"HTTP 500 crash for {raw!r}!")
            finally:
                srv.shutdown()
                srv.server_close()

    # Gate 2: Hostile filenames & Unicode Devanagari paths
    def test_gate2_hostile_and_unicode_filenames(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            # Valid Unicode & spaces/parens stay strictly inside root
            good = app.safe_join(root, "articles/नेपाली (draft).tex")
            self.assertTrue(good.resolve().is_relative_to(root))
            # Leading slash is stripped and confined inside root
            confined = app.safe_join(root, "/etc/passwd")
            self.assertTrue(confined.resolve().is_relative_to(root))
            self.assertNotEqual(str(confined), "/etc/passwd")
            # Hostile traversals and null bytes raise ValueError
            for bad in ("../escape.tex", "a/../../b.tex", "main.tex\x00.pdf"):
                with self.assertRaises(ValueError, msg=f"Should reject {bad!r}"):
                    app.safe_join(root, bad)

    # Gate 3: Concurrent stale-version save race must yield strictly one 200
    def test_gate3_concurrent_save_race(self):
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            (pdir / "demo").mkdir()
            target = pdir / "demo" / "main.tex"
            target.write_text("initial", encoding="utf-8")
            srv, base = self._start_server(pdir)
            try:
                with urllib.request.urlopen(base + "/api/project/demo/file?path=main.tex", timeout=5) as r:
                    ver = json.loads(r.read().decode("utf-8"))["version"]

                def attempt(i: int):
                    payload = json.dumps({
                        "path": "main.tex",
                        "content": f"edit-{i}",
                        "base_version": ver,
                        "author": f"u{i}",
                    }).encode("utf-8")
                    code, _ = self._raw_post(base + "/api/project/demo/file", payload)
                    return code

                with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                    codes = sorted(ex.map(attempt, range(6)))

                self.assertEqual(codes.count(200), 1, f"Expected exactly one 200, got {codes}")
                self.assertEqual(codes.count(409), 5, f"Expected five 409s, got {codes}")
            finally:
                srv.shutdown()
                srv.server_close()

    # Gate 4: ZIP path traversal rejected
    def test_gate4_zip_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            zpath = td_path / "evil.zip"
            dest = td_path / "proj"
            dest.mkdir()
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("main.tex", "safe")
                zf.writestr("../../escaped.tex", "boom")
            with self.assertRaises(ValueError):
                app.import_zip_path_safely(zpath, dest)
            self.assertFalse((td_path / "escaped.tex").exists())
            self.assertFalse((td_path.parent / "escaped.tex").exists())

    # Gate 5: texdiag parser & quickfix ReDoS torture (< 1.5s)
    def test_gate5_texdiag_redos_torture(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "torture.tex"
            evil = (
                "\\documentclass{article}\n\\begin{document}\n"
                + ("\\begin{equation}" * 120) + "\n"
                + ("a & " * 400) + "\\\\\n"
                + ("% " + "x" * 2000 + "\n")
                + "\\cite{" + ("k," * 300) + "}\n"
                + "\\end{document}\n"
            )
            p.write_text(evil, encoding="utf-8")
            t0 = time.monotonic()
            diags = static_checker.check_static(evil, filename="torture.tex")
            log_text = "! Undefined control sequence.\nl.3 " + ("\\foo" * 500) + "\n"
            ldiags = log_explainer.explain_log(log_text, default_file="torture.tex")
            _ = quickfix.propose_fixes(evil, diags + ldiags, filename="torture.tex")
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 1.5, f"texdiag torture took too long: {elapsed:.2f}s")

    # Gate 6: Unauthenticated remote requests blocked on project endpoints
    def test_gate6_remote_unauthenticated_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            (pdir / "demo").mkdir()
            (pdir / "demo" / "main.tex").write_text("secret", encoding="utf-8")
            srv, base = self._start_server(pdir, force_remote=True)
            try:
                for ep in (
                    "/api/project/demo/file?path=main.tex",
                    "/api/project/demo/tree",
                    "/api/project/demo/collab",
                ):
                    try:
                        urllib.request.urlopen(base + ep, timeout=5)
                        self.fail(f"Remote unauthenticated GET {ep} should fail")
                    except urllib.error.HTTPError as exc:
                        self.assertEqual(exc.code, 403, f"Expected 403 for {ep}, got {exc.code}")
            finally:
                srv.shutdown()
                srv.server_close()

    # Gate 7: Frontend static integrity (offline-first, no duplicate IDs, no eval)
    def test_gate7_frontend_static_integrity(self):
        html = Path("static/index.html").read_text(encoding="utf-8")
        js = Path("static/studio.js").read_text(encoding="utf-8")

        ids = re.findall(r'\bid="([^"]+)"', html)
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        self.assertEqual(dupes, [], f"Duplicate HTML IDs: {dupes}")

        self.assertIsNone(re.search(r'<(?:script|link)[^>]+(?:src|href)="https?://', html, re.I),
                          "Found external CDN reference in index.html")
        for bad in (r"\beval\s*\(", r"\bnew\s+Function\s*\(", r"\bdocument\.write\s*\("):
            self.assertIsNone(re.search(bad, js), f"Forbidden JS pattern {bad} in studio.js")
