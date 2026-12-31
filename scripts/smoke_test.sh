#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

echo "=== TeXFast Studio Smoke Test (All Templates + Multi-Engine) ==="

for bin in python3 latexmk pdfinfo; do
  if ! command -v "$bin" >/dev/null 2>&1; then
    echo "ERROR: required binary '$bin' not found on PATH." >&2
    exit 1
  fi
done

if command -v node >/dev/null 2>&1; then
  echo "[1/3] Checking JS syntax..."
  node --check static/studio.js
  node --check collab/server.mjs
else
  echo "[1/3] SKIP: node not found."
fi

echo "[2/3] Multi-engine compile + SyncTeX on samples/hello_paper..."
python3 - << 'EOF'
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(".").resolve()
sys.path.insert(0, str(root))
import app

sample_src = root / "samples" / "hello_paper"
if not sample_src.is_dir():
    raise SystemExit(f"Missing sample project: {sample_src}")

engines = ["pdflatex"]
for eng in ("xelatex", "lualatex"):
    if not shutil.which(eng):
        print(f"SKIP engine {eng}: binary not found on PATH")
        continue
    if eng == "lualatex":
        probe = subprocess.run(
            ["lualatex", "-interaction=nonstopmode", "-halt-on-error", r"\documentclass{article}\begin{document}ok\end{document}"],
            cwd="/tmp", capture_output=True, text=True, timeout=30,
        )
        if probe.returncode != 0:
            print("SKIP engine lualatex: host lualatex failed bare probe (upstream TeX Live bug)")
            continue
    engines.append(eng)

for eng in engines:
    with tempfile.TemporaryDirectory(prefix=f"texfast_{eng}_") as tmp:
        proj = Path(tmp) / "hello_paper"
        shutil.copytree(sample_src, proj)
        result = app.compile_project(proj, main_rel="main.tex", engine_override=eng, timeout_s=120)
        print(f"  [{eng}] ok={result.get('ok')} rc={result.get('returncode')} elapsed_ms={result.get('elapsed_ms')}")
        if not result.get("ok"):
            print(result.get("log_tail", "")[-2000:])
            raise SystemExit(f"FAIL: samples/hello_paper failed with engine={eng}")

        pdf_path, synctex_path = app._find_built_pdf_and_synctex(proj)
        if not pdf_path or not pdf_path.is_file():
            raise SystemExit(f"FAIL: PDF missing for engine={eng}")
        info = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True, check=True)
        pages = 0
        for line in info.stdout.splitlines():
            if line.startswith("Pages:"):
                pages = int(line.split(":", 1)[1].strip())
        if pages < 1:
            raise SystemExit(f"FAIL: 0-page PDF for engine={eng}")
        print(f"    pdf={pdf_path.stat().st_size}B pages={pages}")

        if eng == "pdflatex" and synctex_path and synctex_path.is_file() and shutil.which("synctex"):
            fwd = app._synctex_forward(proj, "main.tex", 10)
            print(f"    synctex_forward={fwd}")
            if not fwd.get("ok"):
                raise SystemExit(f"FAIL: SyncTeX forward failed: {fwd}")

print("PASS: Multi-engine smoke tests succeeded.")
EOF

echo "[3/3] Compiling all 14 built-in templates via app.compile_project()..."
python3 - << 'EOF'
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(".").resolve()
sys.path.insert(0, str(root))
import app

tpl_root = root / "templates"
tpl_dirs = sorted(p for p in tpl_root.iterdir() if p.is_dir() and (p / "main.tex").is_file())
if not tpl_dirs:
    raise SystemExit("No templates found.")

failures = []
for tpl_src in tpl_dirs:
    name = tpl_src.name
    with tempfile.TemporaryDirectory(prefix=f"texfast_tpl_{name}_") as tmp:
        proj = Path(tmp) / name
        shutil.copytree(tpl_src, proj)
        result = app.compile_project(proj, main_rel="main.tex", engine_override="pdflatex", timeout_s=120)
        ok = bool(result.get("ok"))
        pages = 0
        if ok:
            pdf_path, _ = app._find_built_pdf_and_synctex(proj)
            if pdf_path and pdf_path.is_file():
                info = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True, check=True)
                for line in info.stdout.splitlines():
                    if line.startswith("Pages:"):
                        pages = int(line.split(":", 1)[1].strip())
            ok = ok and pages >= 1
        print(f"  template/{name:14s} ok={ok} rc={result.get('returncode')} pages={pages} elapsed_ms={result.get('elapsed_ms')}")
        if not ok:
            failures.append((name, result.get("log_tail", "")[-1500:]))

if failures:
    print("\n--- TEMPLATE FAILURES ---")
    for name, tail in failures:
        print(f"\n=== {name} ===\n{tail}")
    raise SystemExit(f"FAIL: {len(failures)}/{len(tpl_dirs)} templates failed to compile.")

print(f"PASS: All {len(tpl_dirs)}/{len(tpl_dirs)} templates compiled cleanly!")
EOF
