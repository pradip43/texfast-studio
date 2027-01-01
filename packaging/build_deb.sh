#!/usr/bin/env bash
set -euo pipefail

VERSION="1.9.4"
PKG_NAME="texfast-studio"
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="${1:-$ROOT_DIR/dist}"
STAGE="/tmp/${PKG_NAME}_${VERSION}_all"

rm -rf "$STAGE"
mkdir -p \
  "$STAGE/DEBIAN" \
  "$STAGE/opt/texfast-studio" \
  "$STAGE/usr/bin" \
  "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/icons/hicolor/scalable/apps" \
  "$OUT_DIR"

# Copy runtime application files (no tests, build artifacts, caches, or user projects)
for item in app.py collab_store.py team_ai_proxy.py docker_sandbox.py git_sync.py LICENSE README.md texdiag static templates samples collab docker; do
  if [ -e "$ROOT_DIR/$item" ]; then
    cp -r "$ROOT_DIR/$item" "$STAGE/opt/texfast-studio/"
  fi
done
find "$STAGE/opt/texfast-studio" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
find "$STAGE/opt/texfast-studio" -name "*.pyc" -delete 2>/dev/null || true

# Launcher script (stores user projects safely in ~/TeXFastProjects, never inside /opt)
cat > "$STAGE/usr/bin/texfast-studio" << 'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
PROJECTS_DIR="${TEXFAST_PROJECTS_DIR:-$HOME/TeXFastProjects}"
mkdir -p "$PROJECTS_DIR"
exec python3 /opt/texfast-studio/app.py --app-window --projects-dir "$PROJECTS_DIR" "$@"
LAUNCHER
chmod 0755 "$STAGE/usr/bin/texfast-studio"

# Desktop entry & icon
cp "$ROOT_DIR/packaging/texfast-studio.desktop" "$STAGE/usr/share/applications/texfast-studio.desktop"
cp "$ROOT_DIR/packaging/texfast-studio.svg" "$STAGE/usr/share/icons/hicolor/scalable/apps/texfast-studio.svg"

# Debian control metadata
cat > "$STAGE/DEBIAN/control" << CONTROL
Package: ${PKG_NAME}
Version: ${VERSION}
Section: editors
Priority: optional
Architecture: all
Maintainer: TeXFast Studio Contributors
Depends: python3 (>= 3.10)
Recommends: git, latexmk, poppler-utils, texlive-latex-base, texlive-latex-recommended, texlive-latex-extra, texlive-xetex, texlive-luatex, texlive-science, biber
Description: Fast, safe, collaborative LaTeX studio
 Local-first LaTeX editor with persistent incremental builds, non-destructive
 comment-out quick fixes, temp-copy verification, real-time LAN collaboration,
 share links with roles, line attribution, inline comments, and optional AI.
CONTROL

OUT_DEB="$OUT_DIR/${PKG_NAME}_${VERSION}_all.deb"
dpkg-deb --build --root-owner-group "$STAGE" "$OUT_DEB"
rm -rf "$STAGE"
echo "Built: $OUT_DEB"
