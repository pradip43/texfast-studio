"""Unit tests for texfast-studio app helpers (security, ZIP import/export, draft mode)."""
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

import app


class TestAppHelpers(unittest.TestCase):
    def test_safe_join_blocks_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            p = app.safe_join(base, "chapters/intro.tex")
            self.assertEqual(p, (base / "chapters/intro.tex").resolve())
            with self.assertRaises(ValueError):
                app.safe_join(base, "../etc/passwd")
            with self.assertRaises(ValueError):
                app.safe_join(base, "a/../../secret.tex")

    def test_detect_includes_vs_inputs_ignores_comments(self):
        tex = (
            "% \\include{ignored}\n"
            "\\include{ch1}\n"
            "\\input{sections/intro}\n"
            "\\include{ch2} % inline comment\n"
        )
        info = app.detect_includes(tex)
        self.assertEqual(info["includes"], ["ch1", "ch2"])
        self.assertEqual(info["inputs"], ["sections/intro"])

    def test_make_includeonly_wrapper(self):
        tex = "\\documentclass{book}\n\\begin{document}\n\\include{ch1}\n\\include{ch2}\n\\end{document}\n"
        wrapped = app.make_includeonly_wrapper(tex, ["ch1"])
        self.assertIn("\\includeonly{ch1}\n\\begin{document}", wrapped)
        self.assertNotIn("\\includeonly{ch1}", tex)

    def test_latexmk_cmd_enforces_no_shell_escape_by_default(self):
        cmd_default = app.build_latexmk_cmd("xelatex", Path("/tmp/b"), "main.tex")
        self.assertIn("-xelatex", cmd_default)
        self.assertIn("-no-shell-escape", cmd_default)

        cmd_trusted = app.build_latexmk_cmd("pdflatex", Path("/tmp/b"), "main.tex", allow_shell_escape=True)
        self.assertIn("-pdf", cmd_trusted)
        self.assertNotIn("-no-shell-escape", cmd_trusted)

    def test_detect_engine(self):
        self.assertEqual(app.detect_engine("\\usepackage{amsmath}\n"), "pdflatex")
        self.assertEqual(app.detect_engine("\\usepackage{fontspec}\n"), "xelatex")
        self.assertEqual(app.detect_engine("% \\usepackage{fontspec}\n"), "pdflatex")

    def test_zip_import_strips_single_top_dir_and_export_skips_build(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("my_overleaf_proj/main.tex", "\\documentclass{article}\\begin{document}Hi\\end{document}")
            zf.writestr("my_overleaf_proj/refs.bib", "")
            zf.writestr("__MACOSX/._main.tex", "junk")

        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "proj"
            files = app.import_zip_safely(buf.getvalue(), dest)
            self.assertEqual(sorted(files), ["main.tex", "refs.bib"])
            self.assertTrue((dest / "main.tex").is_file())

            # Add build and trash artifacts; export should exclude them
            (dest / ".build").mkdir()
            (dest / ".build/main.aux").write_text("aux")
            (dest / ".trash").mkdir()
            (dest / ".trash/old.tex").write_text("old")

            exported = app.export_zip_bytes(dest)
            with zipfile.ZipFile(io.BytesIO(exported), "r") as zf:
                self.assertEqual(sorted(zf.namelist()), ["main.tex", "refs.bib"])

    def test_zip_import_rejects_zip_slip(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../escape.tex", "bad")
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                app.import_zip_safely(buf.getvalue(), Path(td) / "proj")

    def test_move_to_trash(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            f = proj / "notes.tex"
            f.write_text("hello")
            trashed = app.move_to_trash(proj, f)
            self.assertFalse(f.exists())
            self.assertTrue(trashed.is_file())
            self.assertEqual(trashed.parent, proj / ".trash")


if __name__ == "__main__":
    unittest.main()


class TestV02Helpers(unittest.TestCase):
    def test_scan_outline_and_bibtex(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "main.tex").write_text(
                "% \\section{Ignored}\n\\chapter{Background}\n\\section{Theory}\n",
                encoding="utf-8",
            )
            (proj / "refs.bib").write_text(
                '@article{einstein1905,\n  author = {Einstein, Albert},\n  title = {On the Electrodynamics},\n  year = {1905}\n}\n',
                encoding="utf-8",
            )
            outline = app.scan_outline(proj)
            self.assertEqual([o["title"] for o in outline], ["Background", "Theory"])
            bib = app.scan_bibtex(proj)
            self.assertEqual(len(bib), 1)
            self.assertEqual(bib[0]["key"], "einstein1905")
            self.assertEqual(bib[0]["year"], "1905")

    def test_history_and_clean_cache_keeps_last_good_pdf(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            app.save_history_snapshot(proj, "main.tex", "v1")
            app.save_history_snapshot(proj, "main.tex", "v1")  # deduped
            app.save_history_snapshot(proj, "main.tex", "v2")
            items = app.list_history(proj, "main.tex")
            self.assertEqual(len(items), 2)

            bdir = proj / ".build"
            bdir.mkdir()
            (bdir / "main.aux").write_text("aux")
            (bdir / "last_good.pdf").write_bytes(b"%PDF-1.4")
            removed = app.clean_build_cache(proj, keep_last_good=True)
            self.assertEqual(removed, 1)
            self.assertTrue((bdir / "last_good.pdf").is_file())
            self.assertFalse((bdir / "main.aux").exists())


class TestV03DashboardAndTemplates(unittest.TestCase):
    def test_all_templates_exist_and_have_main_tex(self):
        for tpl in app.TEMPLATES:
            tdir = app.TEMPLATES_DIR / tpl["id"]
            self.assertTrue(tdir.is_dir(), f"Missing template dir: {tpl['id']}")
            self.assertTrue((tdir / "main.tex").is_file(), f"Missing main.tex in {tpl['id']}")

    def test_project_summary_and_clean_copy(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "beamer_deck"
            dst = Path(td) / "beamer_copy"
            app.copy_project_clean(app.TEMPLATES_DIR / "beamer", src)
            (src / ".build").mkdir()
            (src / ".build/junk.aux").write_text("x")

            summary = app.project_summary(src)
            self.assertEqual(summary["doc_class"], "beamer")
            self.assertEqual(summary["file_count"], 1)
            self.assertFalse(summary["has_last_good"])

            app.copy_project_clean(src, dst)
            self.assertTrue((dst / "main.tex").is_file())
            self.assertFalse((dst / ".build").exists())


class TestV05Helpers(unittest.TestCase):
    def test_search_project_and_word_count(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "main.tex").write_text(
                "% ignored comment line\n"
                "\\section{Introduction}\n"
                "Hello world from TeXFast Studio.\n",
                encoding="utf-8",
            )
            hits = app.search_project(proj, "texfast")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["line"], 3)
            words = app.estimate_tex_words((proj / "main.tex").read_text(encoding="utf-8"))
            self.assertGreaterEqual(words, 5)
            self.assertLessEqual(words, 8)

    def test_pin_metadata_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            app.save_meta(pdir, {"pinned": ["alpha"]})
            self.assertEqual(app.load_meta(pdir)["pinned"], ["alpha"])


class TestV06Hardening(unittest.TestCase):
    def test_extract_code_window_marks_target_line(self):
        src = "\n".join(f"line {i}" for i in range(1, 30))
        start, end, snippet = app.extract_code_window(src, 15, radius=3)
        self.assertEqual((start, end), (12, 18))
        self.assertIn(">>   15 | line 15", snippet)

    def test_project_lock_reuses_same_instance(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            self.assertIs(app.get_project_lock(p), app.get_project_lock(p))

    def test_build_mirrors_subdirs_exists_helper(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "chapters").mkdir()
            (p / "main.tex").write_text("\\documentclass{report}\\begin{document}\\end{document}", encoding="utf-8")
            # Even when latexmk is absent, mirroring should not crash
            app.compile_project(p)
            self.assertTrue((p / ".build" / "chapters").is_dir())


class TestV07SafetyFixes(unittest.TestCase):
    def test_last_fix_save_get_and_revert(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            f = proj / "main.tex"
            f.write_text("original content\n", encoding="utf-8")
            bak = app.backup_file_to_trash(proj, f)
            f.write_text("modified content\n", encoding="utf-8")
            app.save_last_fix(proj, "main.tex", bak.name, "Test Fix")
            self.assertEqual(app.get_last_fix(proj)["title"], "Test Fix")
            res = app.revert_last_fix(proj)
            self.assertTrue(res["ok"])
            self.assertEqual(f.read_text(encoding="utf-8"), "original content\n")
            self.assertIsNone(app.get_last_fix(proj))

    def test_trash_list_and_restore_without_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            f = proj / "notes.tex"
            f.write_text("important notes\n", encoding="utf-8")
            trashed = app.move_to_trash(proj, f)
            items = app.list_trash(proj)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["name"], "notes.tex")
            # Put a different file with the same name to verify non-overwrite
            f.write_text("new notes\n", encoding="utf-8")
            res = app.restore_from_trash(proj, trashed.name)
            self.assertTrue(res["ok"])
            self.assertEqual(res["restored_as"], "notes_restored.tex")
            self.assertEqual((proj / "notes_restored.tex").read_text(encoding="utf-8"), "important notes\n")
            self.assertEqual(f.read_text(encoding="utf-8"), "new notes\n")
