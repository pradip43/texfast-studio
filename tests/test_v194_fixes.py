"""Regression tests for TeXFast Studio v1.9.4 fixes."""
from __future__ import annotations

from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

import app
import docker_sandbox


class TestV194Fixes(unittest.TestCase):
    def test_version_consistent_194(self):
        deb = Path("packaging/build_deb.sh").read_text(encoding="utf-8")
        rm = Path("README.md").read_text(encoding="utf-8")
        app_src = Path("app.py").read_text(encoding="utf-8")
        html = Path("static/index.html").read_text(encoding="utf-8")
        self.assertIn('VERSION="1.9.5"', deb)
        self.assertIn("v1.9.5", rm)
        self.assertIn("v1.9.5", html)
        self.assertIn('"version": "1.9.5"', app_src)
        self.assertIn("TeXFast Studio v1.9.5 running at", app_src)

    def test_presence_avatar_uses_author_before_fallback(self):
        js = Path("static/studio.js").read_text(encoding="utf-8")
        self.assertIn('dot.textContent = (u.author || u.name || "?").slice(0, 1).toUpperCase();', js)
        self.assertNotIn("u.author || u.author", js)

    def test_compile_project_keeps_openin_r_openout_p_and_path_fallback(self):
        src = Path("app.py").read_text(encoding="utf-8")
        self.assertIn('safe_tex_env["openin_any"] = "r"', src)
        self.assertIn('safe_tex_env["openout_any"] = "p"', src)
        self.assertIn('if not safe_tex_env.get("PATH"):', src)
        self.assertIn('safe_tex_env["PATH"] = os.defpath', src)

    def test_docker_sandbox_allowed_root_blocks_symlink_and_prefix_trick(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td).resolve()
            root = base / "projects"
            evil_sibling = base / "projects_evil"
            valid_build = root / "paper" / ".build"
            root.mkdir()
            evil_sibling.mkdir()
            valid_build.mkdir(parents=True)

            # Valid path inside allowed_root succeeds
            cmd = docker_sandbox.build_sandboxed_compile_cmd(
                valid_build, "main.tex", allowed_root=root
            )
            self.assertIn(f"{valid_build.resolve()}:/work:rw", cmd)

            # Sibling prefix attack (/projects_evil vs /projects) must raise PermissionError
            with self.assertRaises(PermissionError):
                docker_sandbox.build_sandboxed_compile_cmd(
                    evil_sibling, "main.tex", allowed_root=root
                )

            # Symlink escape outside allowed_root must raise PermissionError
            outside = base / "outside"
            outside.mkdir()
            link = root / "sym_build"
            link.symlink_to(outside)
            with self.assertRaises(PermissionError):
                docker_sandbox.build_sandboxed_compile_cmd(
                    link, "main.tex", allowed_root=root
                )

    def test_port_fallback_picks_next_free_port_when_busy_by_other_app(self):
        # Occupy a port with a non-TeXFast TCP socket
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy_port = blocker.getsockname()[1]
        proc = None
        try:
            with tempfile.TemporaryDirectory() as td:
                proc = subprocess.Popen(
                    [sys.executable, "-u", "app.py", "--host", "127.0.0.1", "--port", str(busy_port), "--projects-dir", td],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                deadline = time.time() + 5.0
                out_lines = []
                matched_port = None
                while time.time() < deadline:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    out_lines.append(line.strip())
                    m = re.search(r"running at http://127\.0\.0\.1:(\d+)", line)
                    if m:
                        matched_port = int(m.group(1))
                        break
                self.assertIsNotNone(matched_port, f"Server did not start on fallback port: {out_lines}")
                self.assertGreater(matched_port, busy_port)
                with urllib.request.urlopen(f"http://127.0.0.1:{matched_port}/api/system-info", timeout=3) as r:
                    self.assertEqual(r.status, 200)
        finally:
            if proc is not None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
            blocker.close()

    def test_resizer_disables_iframe_pointer_events_and_guards_buttons(self):
        js = Path("static/studio.js").read_text(encoding="utf-8")
        self.assertIn('pdf.style.pointerEvents = "none"', js)
        self.assertIn("if ((ev.buttons & 1) === 0) { onUp(); return; }", js)
        self.assertIn('window.addEventListener("blur", onUp)', js)

    def test_browser_fallback_covers_non_chrome(self):
        app_src = Path("app.py").read_text(encoding="utf-8")
        for needle in ("google-chrome", "chromium", "brave-browser", "firefox", "xdg-open", "webbrowser.open"):
            self.assertIn(needle, app_src)
        self.assertEqual(app_src.count('"--new-window"'), 1)
