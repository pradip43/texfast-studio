# TeXFast Studio (`v1.9.4`)

[![TeXFast Studio CI](https://github.com/pradip43/texfast-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/pradip43/texfast-studio/actions/workflows/ci.yml)

A lightweight, local-first LaTeX studio built for theses, magazines, and large documents — powered by pure Python stdlib, TeX Live (`latexmk`), and `texdiag`. Zero Electron, zero Docker, zero required AI, and no cloud compile timeout.

## Why v0.1 exists

Overleaf's free tier limits compiles to 10 seconds, 1 collaborator, and 24-hour history ([plan limits](https://docs.overleaf.com/getting-started/free-and-premium-plans/plan-limits)). `texfast-studio` runs locally on your own TeX Live installation and focuses on four practical fundamentals:

1. **Fast incremental builds** — `latexmk` with persistent `.build/` auxiliary files.
2. **Safe `\includeonly` draft mode** — detects `\include{...}` vs `\input{...}` explicitly, never silently rewrites `\input`, and injects `\includeonly` only into a temporary wrapper inside `.build/`.
3. **Error isolation (`last_good.pdf`)** — when a compile fails, the previous working PDF stays visible while `texdiag` points to exact `file:line:message` diagnostics.
4. **Overleaf `.zip` import/export** — path-traversal-guarded import and clean export excluding `.build/` and `.trash/`.

## Requirements

> **Tip:** If you don't have TeX Live yet, installing the `.deb` with `sudo apt install -y ./texfast-studio_1.9.4_all.deb` pulls in the recommended TeX Live packages automatically.

- Python 3.10+ (stdlib only — no `pip install` needed)
- TeX Live with `latexmk` and at least one engine (`pdflatex`, `xelatex`, or `lualatex`)

> **Scope in v0.1:** TeX Live only (Tectonic postponed). Real-time multiplayer collaboration, plugins, and desktop installers (Tauri) are intentionally deferred.

## Quick Start

```bash
git clone https://github.com/pradip43/texfast-studio.git
cd texfast-studio

# Run unit tests
python3 -m unittest discover -s tests -v

# Start local studio (binds to 127.0.0.1:8765)
python3 app.py
```

Open `http://127.0.0.1:8765`, click **Import Sample** (or **Import Overleaf ZIP**), and press **Recompile**.

You can also run `texdiag` directly from the CLI:

```bash
python3 -m texdiag check path/to/project
python3 -m texdiag explain path/to/main.log
python3 -m texdiag fix path/to/main.tex --log path/to/main.log
```

## Measured Benchmarks (Honest Numbers)

### Real 102-page `xelatex` magazine (58 files, `2 \include`, `50 \input`, `fontspec=True`)

Measured on Ubuntu Linux, Latitude 7420 (8 CPU cores, 15.3 GB RAM, SSD):

| Mode | Result | Time | Pages | Notes |
|---|---|---:|---:|---|
| Naive 2-pass `xelatex` | OK | 22.33 s | 102 | Baseline |
| Clean full (`latexmk`) | OK | 14.23 s | 102 | Full PDF, `??=0` |
| Rebuild (aux kept) | OK | 11.90 s | 102 | 1.2× faster than clean full |
| `\includeonly` (1 pass) | OK | 5.43 s | 68 | 2.6× faster (partial draft PDF) |
| Combined (warm aux + `\includeonly`) | OK | 5.30 s | 68 | 2.7× faster (partial draft PDF) |
| `mylatexformat` / raw `-ini` | FAIL | 180–240 s | — | Timed out with `xelatex` + `fontspec` |

*TikZ externalization was not measured on this document because it contains no TikZ/PGFPlots figures.*

### Deterministic `texdiag` rules vs local `qwen2.5:3b` (`pdflatex`, 29 broken cases, CPU-only)

| Solver | Compile Pass | Pass + Preserved | Precision (when proposed) | Median Time |
|---|---:|---:|---:|---:|
| `qwen2.5:3b` (Ollama) | 16/29 (55.2%) | 15/29 (51.7%) | — | 10.11 s |
| `texdiag` v0.2.0 rules (full log) | 12/29 (41.4%) | 12/29 (41.4%) | 12/14 (85.7%) | 0.16 s (incl. compile) |

*Note: Two `texdiag` v0.2.0 rule failures (swapped `\end{table}`/`\end{tabular}` and missing `\begin{document}`) were patched and covered by regression tests before this v0.1 release. They have not yet been re-scored on the full 29-case harness.*

## Security Policy

- **`-no-shell-escape` is strictly ON by default.** Shell escape can only be enabled per build for trusted local projects (e.g., if you later need TikZ externalization).
- **`127.0.0.1` loopback binding by default.** Do not expose this server to untrusted users without OS-level container/sandbox isolation.
- **Untrusted data handling:** `.tex` files and `.log` output are parsed strictly as plain text data — never executed or interpreted as instructions.
- **No silent edits:** `texdiag fix` returns unified diffs (`safe_auto=False`) and requires explicit user approval before modifying any file. Backups are saved under `.trash/` before applying a patch.
- **Safe deletes & imports:** Deleted files move to `<project>/.trash/`, and Overleaf `.zip` imports guard against path traversal (`..` / absolute paths).

## License

MIT — see [LICENSE](LICENSE).
