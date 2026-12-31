import unittest
from pathlib import Path

from texdiag.models import Diagnostic
from texdiag import propose_fixes, summarize_root_causes
import app


def _d(code, msg, line, expl):
    return Diagnostic(severity="error", code=code, file="main.tex", line=line, message=msg, explanation=expl, suggestion="", source="log")


class TestV17Features(unittest.TestCase):
    def test_siunitx_macros_detected_and_grouped(self):
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\sisetup{per-mode=symbol}\n"
            "Speed is \\qty{5}{\\m/\\s} and value is \\num{3.14}, angle \\ang{45}, unit \\unit{\\kg}.\n"
            "\\end{document}\n"
        )
        diags = [
            _d("E_UNDEF_CMD", "Undefined control sequence.", 3, "Macro \\sisetup is undefined."),
            _d("E_UNDEF_CMD", "Undefined control sequence.", 4, "Macro \\qty is undefined."),
            _d("E_UNDEF_CMD", "Undefined control sequence.", 4, "Macro \\num is undefined."),
            _d("E_UNDEF_CMD", "Undefined control sequence.", 4, "Macro \\ang is undefined."),
            _d("E_UNDEF_CMD", "Undefined control sequence.", 4, "Macro \\unit is undefined."),
        ]
        rcs = summarize_root_causes(diags)
        self.assertTrue(rcs)
        self.assertEqual(rcs[0]["package"], "siunitx")
        self.assertGreaterEqual(rcs[0]["count"], 5)

        fixes = propose_fixes(tex, diags, "main.tex")
        titles = [f.title for f in fixes]
        self.assertTrue(any("siunitx" in t for t in titles), f"Expected siunitx fix, got {titles}")

    def test_mhchem_and_tcolorbox_env_detected(self):
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Water is \\ce{H2O}.\n"
            "\\begin{tcolorbox}Hello\\end{tcolorbox}\n"
            "\\end{document}\n"
        )
        diags = [
            _d("E_UNDEF_CMD", "Undefined control sequence.", 3, "Macro \\ce is undefined."),
            _d("E_UNDEF_ENV", "LaTeX Error: Environment tcolorbox undefined.", 4, "Environment tcolorbox undefined."),
        ]
        fixes = propose_fixes(tex, diags, "main.tex")
        titles = [f.title for f in fixes]
        self.assertTrue(any("mhchem" in t for t in titles), f"Missing mhchem fix: {titles}")
        self.assertTrue(any("tcolorbox" in t for t in titles), f"Missing tcolorbox fix: {titles}")

    def test_latexmk_cmd_includes_synctex(self):
        cmd = app.build_latexmk_cmd("pdflatex", Path("/tmp/build"), "main.tex", allow_shell_escape=False)
        self.assertIn("-synctex=1", cmd)
        self.assertIn("-norc", cmd)
        self.assertIn("-no-shell-escape", cmd)


if __name__ == "__main__":
    unittest.main()


class TestV171LiveSyncTexRoute(unittest.TestCase):
    def test_synctex_status_route_not_404(self):
        import json, tempfile, threading, urllib.request
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "demo"
            proj.mkdir()
            (proj / "main.tex").write_text("\\documentclass{article}\\begin{document}Hi\\end{document}\n")
            from http.server import ThreadingHTTPServer
            srv = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(Path(td)))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/project/demo/synctex-status") as r:
                    self.assertEqual(r.status, 200)
                    data = json.loads(r.read().decode("utf-8"))
                    self.assertIn("synctex_available", data)
                    self.assertIn("pdftoppm_available", data)
            finally:
                srv.shutdown()
                srv.server_close()


class TestDraftModeUsePretex(unittest.TestCase):
    def test_includeonly_uses_usepretex_and_sanitizes(self):
        cmd = app.build_latexmk_cmd(
            "xelatex",
            Path("/tmp/build"),
            "main.tex",
            allow_shell_escape=False,
            includeonly=["chapters/ch1", "bad\\input{evil}", "chapters/ch2"],
        )
        self.assertIn("-usepretex=\\includeonly{chapters/ch1,chapters/ch2}", cmd)
        self.assertEqual(cmd[-1], "main.tex")


class TestUploadBackupAndCrossFilePkg(unittest.TestCase):
    def test_upload_creates_history_backup_before_overwrite(self):
        import json, tempfile, threading, urllib.request
        from http.server import ThreadingHTTPServer
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "demo"
            proj.mkdir()
            (proj / "main.tex").write_text("ORIGINAL CONTENT\n", encoding="utf-8")
            srv = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(Path(td)))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/project/demo/upload?path=main.tex",
                    data=b"NEW UPLOADED CONTENT\n",
                    method="POST",
                )
                with urllib.request.urlopen(req) as r:
                    self.assertEqual(r.status, 201)
                    data = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(data.get("backed_up"))
                self.assertEqual((proj / "main.tex").read_text(encoding="utf-8"), "NEW UPLOADED CONTENT\n")
                snaps = list((proj / ".build_history").rglob("*.snap"))
                self.assertTrue(snaps, "Expected a .snap backup before upload overwrite")
                self.assertEqual(snaps[0].read_text(encoding="utf-8"), "ORIGINAL CONTENT\n")
            finally:
                srv.shutdown()
                srv.server_close()


class TestV172SmallFixes(unittest.TestCase):
    def test_magic_tex_program_comment_detected(self):
        self.assertEqual(app.detect_engine("% !TEX program = lualatex\n\\documentclass{article}"), "lualatex")
        self.assertEqual(app.detect_engine("% !TEX TS-program = xelatex\n\\documentclass{article}"), "xelatex")
        self.assertEqual(app.detect_engine("\\documentclass{article}"), "pdflatex")

    def test_unicode_nepali_project_name_allowed(self):
        self.assertEqual(app.safe_project_name("सममिति पत्रिका 27"), "सममिति_पत्रिका_27")
        with self.assertRaises(ValueError):
            app.safe_project_name("../evil")
        with self.assertRaises(ValueError):
            app.safe_project_name("a/b")

    def test_history_key_no_collision(self):
        self.assertNotEqual(app._history_key("a/b.tex"), app._history_key("a__b.tex"))


class TestForceRebuildForSyncTex(unittest.TestCase):
    def test_force_rebuild_adds_g_flag(self):
        cmd = app.build_latexmk_cmd("xelatex", Path("/tmp/b"), "main.tex", force_rebuild=True)
        self.assertIn("-g", cmd)
        self.assertIn("-synctex=1", cmd)


class TestNoFalsePositiveRootCause(unittest.TestCase):
    def test_loaded_package_and_warnings_never_flagged(self):
        tex = "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}Hi\\end{document}\n"
        diags = [
            Diagnostic("error", "E_UNDEF_CMD", "main.tex", 3, "Undefined control sequence.", "Macro \\SI is undefined.", "", "log"),
            Diagnostic("warning", "W_OTHER", "main.tex", 3, "Warning mentioning \\qty", "Mentions \\unit", "", "log"),
        ]
        self.assertEqual(summarize_root_causes(diags, tex), [])


class TestSystemInfoRoute(unittest.TestCase):
    def test_system_info_returns_200_with_tools(self):
        import json, tempfile, threading, urllib.request
        from http.server import ThreadingHTTPServer
        with tempfile.TemporaryDirectory() as td:
            srv = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(Path(td)))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/system-info") as r:
                    self.assertEqual(r.status, 200)
                    data = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(str(data.get("version", "")).startswith("1."))
                    self.assertIn("latexmk", data.get("tools", {}))
            finally:
                srv.shutdown()
                srv.server_close()


class TestTeamProxyRouting(unittest.TestCase):
    def test_team_proxy_does_not_fall_through_to_ollama(self):
        import json, tempfile, threading, urllib.request, urllib.error
        from http.server import ThreadingHTTPServer
        with tempfile.TemporaryDirectory() as td:
            srv = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(Path(td)))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/ai/assist",
                    data=json.dumps({"provider": "team_proxy", "prompt": "hi"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req)
                self.assertEqual(ctx.exception.code, 503)
                body = json.loads(ctx.exception.read().decode("utf-8"))
                self.assertIn("Team AI Proxy", body.get("error", ""))
            finally:
                srv.shutdown()
                srv.server_close()


class TestSecurityReservedPaths(unittest.TestCase):
    def test_mkdir_blocks_reserved_and_symlink_escape(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / ".git").mkdir()
            with self.assertRaises(ValueError):
                app.assert_not_reserved(".git/hooks")
            with self.assertRaises(ValueError):
                app.assert_not_reserved(".latexmkrc")
            link = p / "sneaky"
            link.symlink_to(p / ".git")
            with self.assertRaises(ValueError):
                app.assert_resolved_not_reserved(p, link)


class TestGitSyncHardening(unittest.TestCase):
    def test_validate_url_rejects_whitespace(self):
        import git_sync
        with self.assertRaises(ValueError):
            git_sync._validate_remote_url("https://github.com/u/r.git --upload-pack=evil")

    def test_resolve_conflict_blocks_reserved_files(self):
        import git_sync, tempfile
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / ".git").mkdir()
            res = git_sync.resolve_conflict(p, ".latexmkrc", "ours")
            self.assertFalse(res["ok"])
            self.assertIn("blocked", res["error"].lower())


class TestCollabStoreHardening(unittest.TestCase):
    def test_norm_rel_preserves_dotfiles(self):
        import collab_store
        self.assertEqual(collab_store._norm_rel("././articles/a.tex"), "articles/a.tex")
        self.assertEqual(collab_store._norm_rel(".hidden/a.tex"), ".hidden/a.tex")
        self.assertEqual(collab_store._norm_rel("./.latexmkrc"), ".latexmkrc")

    def test_toggle_lock_matches_trimmed_author(self):
        import collab_store, tempfile
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            res1 = collab_store.toggle_lock(proj, "main.tex", author="Alice")
            self.assertTrue(res1["locked"])
            res2 = collab_store.toggle_lock(proj, "main.tex", author="  Alice  ")
            self.assertFalse(res2["locked"])

    def test_add_comment_handles_non_numeric_line(self):
        import collab_store, tempfile
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            c = collab_store.add_comment(proj, "./articles/a.tex", "not-a-number", "Nice section")
            self.assertEqual(c["line"], 1)
            self.assertEqual(c["file"], "articles/a.tex")

    def test_presence_capped_and_empty_room_pruned(self):
        import collab_store
        room_name = "_test_cap_room_"
        collab_store._PRESENCE.pop(room_name, None)
        for i in range(collab_store.MAX_PRESENCE_PER_PROJECT + 15):
            collab_store.heartbeat(room_name, f"c{i}", "User", "#3b82f6", "main.tex")
        self.assertLessEqual(len(collab_store.get_presence(room_name)), collab_store.MAX_PRESENCE_PER_PROJECT)
        for v in collab_store._PRESENCE[room_name].values():
            v["seen"] = 0.0
        self.assertEqual(collab_store.get_presence(room_name), [])
        self.assertNotIn(room_name, collab_store._PRESENCE)

    def test_broker_unsubscribe_prunes_empty_list(self):
        import collab_store
        b = collab_store.EventBroker()
        q = b.subscribe("proj_x")
        self.assertIn("proj_x", b._subs)
        b.unsubscribe("proj_x", q)
        self.assertNotIn("proj_x", b._subs)


class TestDockerSandboxHardening(unittest.TestCase):
    def test_sandbox_cmd_includes_norc_and_no_double_dash(self):
        import docker_sandbox, tempfile
        with tempfile.TemporaryDirectory() as td:
            cmd = docker_sandbox.build_sandboxed_compile_cmd(Path(td), "./main.tex")
            self.assertIn("-norc", cmd)
            self.assertNotIn("--", cmd)
            self.assertEqual(cmd[-1], "main.tex")

    def test_sandbox_cmd_rejects_flag_or_traversal_path(self):
        import docker_sandbox, tempfile
        with tempfile.TemporaryDirectory() as td:
            for bad in ("-e", "../evil.tex", "/etc/passwd"):
                with self.assertRaises(ValueError):
                    docker_sandbox.build_sandboxed_compile_cmd(Path(td), bad)


class TestStaticCheckerHardening(unittest.TestCase):
    def test_skip_dirs_ignores_build_and_collab(self):
        from texdiag import static_checker
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "main.tex").write_text(r"\section{A}\label{sec:a}", encoding="utf-8")
            (p / ".build").mkdir()
            (p / ".build" / "dup.tex").write_text(r"\label{sec:a}", encoding="utf-8")
            (p / ".build_history").mkdir()
            (p / ".build_history" / "old.tex").write_text(r"\label{sec:a}", encoding="utf-8")
            (p / ".collab").mkdir()
            (p / ".collab" / "c.tex").write_text(r"\label{sec:a}", encoding="utf-8")
            diags = static_checker.check_project_refs(p)
            self.assertEqual([d for d in diags if d.code == "S_DUPLICATE_LABEL"], [])

    def test_code_after_end_verbatim_is_checked(self):
        from texdiag import static_checker
        txt = "\\begin{verbatim}x\\end{verbatim} \\textbf{oops\n"
        diags = static_checker.check_static(txt)
        self.assertTrue(any(d.code == "S_UNCLOSED_BRACE" for d in diags))

    def test_bib_preamble_and_string_not_treated_as_keys(self):
        from texdiag import static_checker
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "refs.bib").write_text("@string{foo = {bar}}\n@article{realkey, title={T}}\n", encoding="utf-8")
            (p / "main.tex").write_text(r"\cite{foo} \cite{realkey}", encoding="utf-8")
            diags = static_checker.check_project_refs(p)
            missing = [d for d in diags if d.code == "S_MISSING_CITE"]
            self.assertEqual(len(missing), 1)
            self.assertIn("foo", missing[0].message)


class TestQuickFixAndLogExplainerStrict(unittest.TestCase):
    def test_log_explainer_emits_e_undef_env(self):
        from texdiag import log_explainer, quickfix
        log = "! LaTeX Error: Environment tcolorbox undefined.\nl.12 \\begin{tcolorbox}\n"
        diags = log_explainer.explain_log(log)
        self.assertEqual(len(diags), 1)
        self.assertEqual(diags[0].code, "E_UNDEF_ENV")
        roots = quickfix.summarize_root_causes(diags, "\\documentclass{article}\n\\begin{document}\n")
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0]["package"], "tcolorbox")

    def test_has_package_ignores_commented_usepackage(self):
        from texdiag import quickfix
        tex = "\\documentclass{article}\n% \\usepackage{siunitx}\n\\begin{document}\n"
        self.assertFalse(quickfix._has_package(tex, "siunitx"))

    def test_wrap_bare_math_macro_does_not_split_cdots(self):
        from texdiag import quickfix
        self.assertIsNone(quickfix._wrap_bare_math_macro("a, \\cdots, b"))
        self.assertEqual(quickfix._wrap_bare_math_macro("a \\cdot b"), "a $\\cdot$ b")

    def test_escape_ampersand_handles_double_backslash_before_comment(self):
        from texdiag import quickfix
        self.assertEqual(quickfix._escape_ampersand_line("A & B \\\\% keep & here\n"), "A \\& B \\\\% keep & here\n")
