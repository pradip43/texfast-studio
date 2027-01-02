# Changelog

All notable changes to TeXFast Studio are documented in this file.

## [1.9.5] - 2027-01-02

### Changed
- **Minimal Overleaf-style Home Dashboard (`static/index.html`, `static/studio.css`, `static/studio.js`)**: Replaced heavy gradient cards and 3-column stat boxes with a flat, calm projects table (default **List** view), compact inline summary line, underline status tabs, subtle forest-green accents (`#1f883d`), hover-revealed icon actions, and single-line `+ Template` starter pills.
- **Balanced pagination & labels (`static/studio.js`)**: Added **Show all X projects** toggle to **List** view (10 most recent by default) and bumped **Grid** view cap from `8` → `9` (clean 3×3 grid), with singular/plural `1 file` grammar fix.
- **Clickable table rows**: Clicking anywhere on a project row opens it directly.

### Fixed
- **Grid card action buttons (`static/studio.css`)**: Removed a legacy rule that stacked **Open** and icon buttons vertically in Grid view; aligned **Use template** buttons along a shared baseline across template rows.
- **Version sync**: Bumped all version strings (including the sidebar label in `static/index.html`) to `1.9.5` and added a regression check in `tests/test_v194_fixes.py`.

## [1.9.4] - 2027-01-01

### Fixed
- **PDF splitter drag trap (`static/studio.js`)**: Disabled `pointer-events` on `#pdfFrame` while dragging `.resizer`, and automatically ended drag on `mouseup`, `blur`, `pointercancel`, or `(ev.buttons & 1) === 0` so the divider never sticks to the cursor.
- **Collaborator presence avatar (`static/studio.js`)**: Fixed top-bar presence dot displaying `?` instead of the collaborator's real initial by reading `u.author || u.name || "?"` (and removed a duplicate fallback in the online list).
- **Missing `PATH` safeguard (`app.py`)**: Preserved `PATH` with an `os.defpath` fallback in `compile_project()` when launched from minimal/stripped environments.
- **Version consistency**: Synced version strings across `app.py`, `packaging/build_deb.sh`, and `README.md` to `1.9.4`.

### Added
- **Smart free-port fallback (`app.py`)**: When port `8765` is occupied by TeXFast Studio itself, it reopens the existing browser window; when occupied by another app, it automatically binds to the next free port (`8766`–`8785`).
- **Docker sandbox root validation (`docker_sandbox.py`)**: Added optional `allowed_root` check using `Path.is_relative_to()` to block symlink escapes and sibling-prefix path tricks.
- **Regression test suite (`tests/test_v194_fixes.py`)**: Added 6 tests covering version sync, presence initial, `openin_any`/`PATH` safeguards, Docker root boundary checks, free-port fallback, and PDF splitter drag handling (`123` total unit tests).

## [1.9.3] - 2026-12-31

### Added
- GitHub Actions CI testing real TeX Live (`pdflatex`, `xelatex`, `lualatex`), SyncTeX, all 14 built-in templates, Evil Gates 1–7, and automated `.deb` packaging.
- Dynamic AI Assist UI labels showing active BYOK/Team Proxy model and a direct **Settings →** shortcut.
- Documented automatic `apt` installation of recommended TeX Live packages.

### Fixed
- **`lualatex` on TeX Live 2024+ (`app.py`)**: Changed `openin_any` from `"p"` to `"r"` so `luaotfload` can read `ScriptExtensions.txt` while keeping `openout_any="p"` and `-no-shell-escape`.
