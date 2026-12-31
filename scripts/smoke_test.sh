#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

echo "=== TeXFast Studio Smoke Test ==="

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

echo "[2/3] Compiling real sample project via app.compile_project()..."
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

with tempfile.TemporaryDirectory(prefix="texfast_smoke_") as tmp:
    proj = Path(tmp) / "hello_paper"
    shutil.copytree(sample_src, proj)

    result = app.compile_project(proj, main_rel="main.tex", engine_override="pdflatex", timeout_s=120)
    print("Compile result keys:", sorted(result.keys()))
    print("Compile ok:", result.get("ok"), "rc:", result.get("returncode"), "elapsed_ms:", result.get("elapsed_ms"))

    if not result.get("ok"):
        print("--- LOG TAIL ---")
        print(result.get("log_tail", "")[-2000:])
        raise SystemExit("FAIL: samples/hello_paper failed to compile via app.compile_project()")

    pdf_path, synctex_path = app._find_built_pdf_and_synctex(proj)
    if not pdf_path or not pdf_path.is_file():
        raise SystemExit("FAIL: PDF was not produced.")
    print("Built PDF:", pdf_path, f"({pdf_path.stat().st_size} bytes)")

    info = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True, check=True)
    for line in info.stdout.splitlines():
        if line.startswith("Pages:"):
            print("PDF", line)
            pages = int(line.split(":", 1)[1].strip())
            if pages < 1:
                raise SystemExit("FAIL: PDF has 0 pages.")

    if synctex_path and synctex_path.is_file() and shutil.which("synctex"):
        fwd = app._synctex_forward(proj, "main.tex", 10)
        print("SyncTeX forward result:", fwd)
    else:
        print("SKIP: synctex binary or .synctex.gz not available.")

print("PASS: Real latexmk compile + PDF check succeeded.")
EOF

echo "[3/3] Compiling templates/article via app.compile_project()..."
python3 - << 'EOF'
import shutil
import sys
import tempfile
from pathlib import Path

root = Path(".").resolve()
sys.path.insert(0, str(root))
import app

tpl_src = root / "templates" / "article"
if not (tpl_src / "main.tex").is_file():
    raise SystemExit(f"Missing template: {tpl_src}")

with tempfile.TemporaryDirectory(prefix="texfast_tpl_") as tmp:
    proj = Path(tmp) / "article"
    shutil.copytree(tpl_src, proj)
    result = app.compile_project(proj, main_rel="main.tex", engine_override="pdflatex", timeout_s=120)
    print("Template article ok:", result.get("ok"), "rc:", result.get("returncode"))
    if not result.get("ok"):
        print(result.get("log_tail", "")[-2000:])
        raise SystemExit("FAIL: templates/article failed to compile.")

print("PASS: All smoke tests succeeded.")
EOF
