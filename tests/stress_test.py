#!/usr/bin/env python3
"""End-to-end stress test for TeXFast Studio v0.6.

Run on a machine with TeX Live installed:
    python3 tests/stress_test.py
"""
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402


def main():
    if not shutil.which("latexmk"):
        print("FAIL: latexmk not found on PATH.")
        return 1

    failures = []
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)

        # 1. Compile ALL 8 templates end-to-end with -no-shell-escape
        print("== 1. Compiling all 8 starter templates ==")
        for tpl in app.TEMPLATES:
            tid = tpl["id"]
            proj = base / f"tpl_{tid}"
            app.copy_project_clean(app.TEMPLATES_DIR / tid, proj)
            res = app.compile_project(proj, allow_shell_escape=False)
            status = "PASS" if res.get("ok") else "FAIL"
            elapsed = res.get("elapsed_ms", 0)
            print(f"  [{status}] {tid:12s} {elapsed:7.1f} ms  engine={res.get('engine')}  diags={len(res.get('diagnostics', []))}")
            if not res.get("ok"):
                failures.append(f"template:{tid} -> {res.get('error') or res.get('diagnostics', [])[:2]}")

        # 2. Error isolation keeps last_good.pdf intact
        print("\n== 2. Error isolation & last_good.pdf check ==")
        proj = base / "err_iso"
        app.copy_project_clean(app.TEMPLATES_DIR / "article", proj)
        r1 = app.compile_project(proj)
        assert r1["ok"], "Initial compile should succeed"
        main_p = proj / "main.tex"
        broken = main_p.read_text(encoding="utf-8").replace("\\usepackage{booktabs}", "")
        main_p.write_text(broken, encoding="utf-8")
        r2 = app.compile_project(proj)
        iso_ok = (not r2["ok"]) and r2["has_last_good"] and len(r2["fixes"]) >= 1
        print(f"  [{'PASS' if iso_ok else 'FAIL'}] last_good.pdf preserved={r2['has_last_good']}, quick_fixes={len(r2['fixes'])}")
        if not iso_ok:
            failures.append("error_isolation")

        # 3. Broken child \include file produces a fix targeting that child file
        print("\n== 3. Multi-file child error detection ==")
        proj3 = base / "multifile"
        app.copy_project_clean(app.TEMPLATES_DIR / "thesis", proj3)
        ch1 = proj3 / "chapters/ch1_introduction.tex"
        ch1.write_text(ch1.read_text(encoding="utf-8") + "\nR & D note\n", encoding="utf-8")
        r3 = app.compile_project(proj3)
        child_fixes = [f for f in r3["fixes"] if "ch1_introduction.tex" in f["file"]]
        mf_ok = (not r3["ok"]) and bool(child_fixes)
        print(f"  [{'PASS' if mf_ok else 'FAIL'}] child fixes={[f['code'] + ':' + f['file'] for f in child_fixes]}")
        if not mf_ok:
            failures.append("multifile_child_fix")

        # 4. Concurrent compile lock check
        print("\n== 4. Per-project compile lock concurrency ==")
        proj4 = base / "lock_test"
        app.copy_project_clean(app.TEMPLATES_DIR / "thesis", proj4)
        results = []

        def worker():
            results.append(app.compile_project(proj4))

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        time.sleep(0.05)
        t2.start()
        t1.join()
        t2.join()
        saw_busy = any(r.get("busy") for r in results)
        saw_ok = any(r.get("ok") for r in results)
        print(f"  [{'PASS' if (saw_ok and saw_busy) else 'INFO'}] saw_ok={saw_ok}, saw_busy={saw_busy}")

        # 5. Filename with spaces & Unicode
        print("\n== 5. Spaces & Unicode filename test ==")
        proj5 = base / "unicode_proj"
        proj5.mkdir()
        (proj5 / "section résumé.tex").write_text("Hello world café.\n", encoding="utf-8")
        (proj5 / "main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n\\input{section résumé.tex}\n\\end{document}\n",
            encoding="utf-8",
        )
        r5 = app.compile_project(proj5, engine_override="xelatex")
        print(f"  [{'PASS' if r5.get('ok') else 'FAIL'}] unicode input compiled ok={r5.get('ok')}")
        if not r5.get("ok"):
            failures.append("unicode_filename")

    print("\n" + ("ALL STRESS TESTS PASSED" if not failures else f"FAILURES ({len(failures)}): {failures}"))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
