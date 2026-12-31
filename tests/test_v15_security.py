from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app
import collab_store


class TestV15SecurityAndSafety(unittest.TestCase):
    def test_latexmk_passes_norc_and_no_shell_escape(self):
        cmd = app.build_latexmk_cmd("pdflatex", Path("/tmp/out"), "main.tex", allow_shell_escape=False)
        self.assertIn("-norc", cmd)
        self.assertIn("-no-shell-escape", cmd)

    def test_assert_not_reserved_blocks_internal_and_rc(self):
        for bad in ("", ".", "./", ".git/config", ".collab/shares.json", ".build/last_good.pdf", ".latexmkrc", "sub/latexmkrc", "../secret"):
            with self.assertRaises(ValueError, msg=f"Should block: {bad}"):
                app.assert_not_reserved(bad)
        app.assert_not_reserved("main.tex")
        app.assert_not_reserved("sections/01_intro.tex")

    def test_zip_import_drops_git_and_latexmkrc(self):
        with tempfile.TemporaryDirectory() as td:
            zp = Path(td) / "test.zip"
            dest = Path(td) / "out"
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("proj/main.tex", "\\documentclass{article}\\begin{document}Hi\\end{document}")
                zf.writestr("proj/.git/config", "[core]\n\tsshCommand = evil")
                zf.writestr("proj/.latexmkrc", "system('echo pwned');")
            extracted = app.import_zip_path_safely(zp, dest)
            self.assertIn("main.tex", extracted)
            self.assertFalse((dest / ".git").exists())
            self.assertFalse((dest / ".latexmkrc").exists())

    def test_load_meta_preserves_archived(self):
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            app.save_meta(pdir, {"pinned": ["a"], "archived": ["b", "c"]})
            loaded = app.load_meta(pdir)
            self.assertEqual(loaded["pinned"], ["a"])
            self.assertEqual(loaded["archived"], ["b", "c"])

    def test_concurrent_comments_not_lost(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            def post(i):
                return collab_store.add_comment(proj, "main.tex", i + 1, f"note {i}", author=f"u{i}")
            with ThreadPoolExecutor(max_workers=10) as ex:
                results = list(ex.map(post, range(30)))
            self.assertEqual(len(results), 30)
            stored = collab_store.list_comments(proj, "main.tex")
            self.assertEqual(len(stored), 30)

    def test_file_version_changes_on_edit(self):
        v1 = app.file_version(b"hello")
        v2 = app.file_version(b"hello world")
        self.assertNotEqual(v1, v2)
        self.assertEqual(len(v1), 16)


if __name__ == "__main__":
    unittest.main()
