# TeXFast Studio Collaboration Architecture (v0.8 -> v0.9)

## Included & working now (`v0.8`, pure Python stdlib)
No extra packages or Node.js required — runs directly inside `app.py`:
- **Live Sync (SSE):** `/api/project/<name>/events` pushes file saves, locks, comments, and presence updates in real time across tabs and devices on the same Wi-Fi/LAN (`python3 app.py --host 0.0.0.0`).
- **Share Links & Roles (RBAC):** Owner, Editor, Reviewer, and Viewer roles verified server-side via `?share=<token>` or the `X-Share-Token` header.
- **Who Edited Which Part (Blame):** Line-level author attribution stored in `.collab/blame/` via `difflib.SequenceMatcher`.
- **Inline Review Comments:** File + line anchored comments with Resolve/Reopen in `.collab/comments.json`.
- **Soft Section Locking:** One-click file lock/unlock in `.collab/locks.json` so teammates don't collide while rewriting a chapter or article.

## Planned production upgrade (`v0.9`, Internet scale for 20–40+ users)
For simultaneous character-by-character typing in the same sentence across the internet:
1. Replace the textarea with **CodeMirror 6** + `y-codemirror.next`.
2. Add a **Hocuspocus** (Node.js) WebSocket backend using **Yjs CRDT** + `y-indexeddb` offline cache.
3. Persist document states in **PostgreSQL** and isolate compiles inside disposable **Docker containers** (`-no-shell-escape`, `--safer`, non-root, CPU/RAM/time caps).
4. Add a rate-limited **Team AI Proxy** endpoint holding one encrypted API key server-side.
