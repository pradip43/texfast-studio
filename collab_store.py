"""Pure-Python collaboration store for TeXFast Studio v1.6.0.

Thread-safe read-modify-write JSON storage with unique temp filenames so
concurrent share creation, comment posts/resolves, locks, and blame updates
never corrupt or lose data.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import secrets
import threading
import time
from typing import Dict, List, Optional

ROLES = ("owner", "editor", "reviewer", "viewer")
ROLE_RANK = {"viewer": 1, "reviewer": 2, "editor": 3, "owner": 4}
PRESENCE_TTL_S = 45.0
MAX_PRESENCE_PER_PROJECT = 100

_STORE_LOCK = threading.RLock()
_PRESENCE_LOCK = threading.Lock()
_PRESENCE: Dict[str, Dict[str, dict]] = {}


def _collab_dir(project_dir: Path) -> Path:
    d = project_dir / ".collab"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _norm_rel(rel: str) -> str:
    """Normalize a relative project path without stripping leading dots from dotfiles."""
    s = (rel or "").replace("\\", "/").strip()
    while s.startswith("./"):
        s = s[2:]
    return s.lstrip("/")


def _file_key(rel: str) -> str:
    norm = _norm_rel(rel).strip("/")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "__", norm)[:60] or "file"
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:10]
    return f"{safe}_{digest}"


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f"{path.name}.{os.getpid()}.{secrets.token_hex(6)}.tmp"
    try:
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


# ------------------------------------------------------------------
# 1. Share links & Role-Based Access Control (RBAC)
# ------------------------------------------------------------------
def list_share_links(project_dir: Path) -> List[dict]:
    with _STORE_LOCK:
        data = _read_json(_collab_dir(project_dir) / "shares.json", {"links": []})
        return list(data.get("links", []))


def create_share_link(project_dir: Path, role: str = "editor", label: str = "") -> dict:
    with _STORE_LOCK:
        role = role.lower().strip()
        if role not in ROLES or role == "owner":
            role = "editor"
        token = secrets.token_urlsafe(12)
        entry = {
            "token": token,
            "role": role,
            "label": (label or f"{role.title()} invite").strip()[:60],
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        p = _collab_dir(project_dir) / "shares.json"
        links = list(_read_json(p, {"links": []}).get("links", []))
        links.append(entry)
        _write_json(p, {"links": links})
        return entry


def revoke_share_link(project_dir: Path, token: str) -> bool:
    with _STORE_LOCK:
        p = _collab_dir(project_dir) / "shares.json"
        links = list(_read_json(p, {"links": []}).get("links", []))
        new_links = [lk for lk in links if lk.get("token") != token]
        if len(new_links) == len(links):
            return False
        _write_json(p, {"links": new_links})
        return True


def resolve_role(project_dir: Path, token: str = "") -> str:
    """Resolve user role. Empty token = local workspace owner; valid token = its role; invalid = ''."""
    tok = (token or "").strip()
    if not tok:
        return "owner"
    for lk in list_share_links(project_dir):
        if secrets.compare_digest(str(lk.get("token", "")), tok):
            r = str(lk.get("role", "viewer")).lower()
            return r if r in ROLES else "viewer"
    return ""


def role_allows(role: str, required: str) -> bool:
    return ROLE_RANK.get(role, 0) >= ROLE_RANK.get(required, 99)


# ------------------------------------------------------------------
# 2. Line-level Author Attribution ("Blame")
# ------------------------------------------------------------------
def _blame_path(project_dir: Path, rel: str) -> Path:
    return _collab_dir(project_dir) / "blame" / f"{_file_key(rel)}.json"


def get_blame(project_dir: Path, rel: str) -> List[dict]:
    with _STORE_LOCK:
        data = _read_json(_blame_path(project_dir, rel), {"lines": []})
        return list(data.get("lines", []))


def update_blame(
    project_dir: Path,
    rel: str,
    old_text: str,
    new_text: str,
    author: str = "You",
    color: str = "#3b82f6",
) -> List[dict]:
    with _STORE_LOCK:
        old_lines = old_text.splitlines()
        new_lines = new_text.splitlines()
        prev = list(_read_json(_blame_path(project_dir, rel), {"lines": []}).get("lines", []))
        while len(prev) < len(old_lines):
            prev.append({"author": "Initial", "color": "#64748b", "ts": ""})
        ts = time.strftime("%Y-%m-%d %H:%M")
        stamp = {"author": (author or "You").strip()[:40], "color": color or "#3b82f6", "ts": ts}
        out: List[dict] = []
        sm = difflib.SequenceMatcher(None, old_lines, new_lines)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i1, i2):
                    out.append(prev[k])
            else:
                for _ in range(j1, j2):
                    out.append(dict(stamp))
        _write_json(_blame_path(project_dir, rel), {"lines": out})
        return out


# ------------------------------------------------------------------
# 3. Inline Review Comments
# ------------------------------------------------------------------
def _comments_path(project_dir: Path) -> Path:
    return _collab_dir(project_dir) / "comments.json"


def list_comments(project_dir: Path, rel: Optional[str] = None) -> List[dict]:
    with _STORE_LOCK:
        data = _read_json(_comments_path(project_dir), {"items": []})
        items = list(data.get("items", []))
        if rel:
            clean = _norm_rel(rel)
            items = [c for c in items if _norm_rel(c.get("file", "")) == clean]
        return items


def add_comment(
    project_dir: Path,
    rel: str,
    line: int,
    text: str,
    author: str = "You",
    color: str = "#3b82f6",
) -> dict:
    with _STORE_LOCK:
        clean_text = (text or "").strip()[:1000]
        if not clean_text:
            raise ValueError("Comment cannot be empty.")
        p = _comments_path(project_dir)
        items = list(_read_json(p, {"items": []}).get("items", []))
        try:
            line_num = max(1, int(line or 1))
        except (TypeError, ValueError):
            line_num = 1
        item = {
            "id": secrets.token_hex(6),
            "file": _norm_rel(rel) or "main.tex",
            "line": line_num,
            "author": (author or "You").strip()[:40],
            "color": color or "#3b82f6",
            "text": clean_text,
            "resolved": False,
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        items.insert(0, item)
        _write_json(p, {"items": items})
        return item


def set_comment_resolved(project_dir: Path, comment_id: str, resolved: bool = True) -> Optional[dict]:
    with _STORE_LOCK:
        p = _comments_path(project_dir)
        items = list(_read_json(p, {"items": []}).get("items", []))
        found = None
        for item in items:
            if item.get("id") == comment_id:
                item["resolved"] = bool(resolved)
                found = item
                break
        if found is not None:
            _write_json(p, {"items": items})
        return found


# ------------------------------------------------------------------
# 4. Soft File / Section Locking
# ------------------------------------------------------------------
def _locks_path(project_dir: Path) -> Path:
    return _collab_dir(project_dir) / "locks.json"


def get_locks(project_dir: Path) -> Dict[str, dict]:
    with _STORE_LOCK:
        data = _read_json(_locks_path(project_dir), {"locks": {}})
        return dict(data.get("locks", {}))


def toggle_lock(
    project_dir: Path,
    rel: str,
    author: str = "You",
    color: str = "#3b82f6",
    force_unlock: bool = False,
) -> dict:
    with _STORE_LOCK:
        clean = _norm_rel(rel)
        if not clean:
            raise ValueError("File path is required.")
        norm_author = (author or "You").strip()[:40]
        p = _locks_path(project_dir)
        locks = dict(_read_json(p, {"locks": {}}).get("locks", {}))
        existing = locks.get(clean)
        if existing:
            if existing.get("author") == norm_author or force_unlock:
                del locks[clean]
                _write_json(p, {"locks": locks})
                return {"locked": False, "file": clean, "lock": None}
            return {"locked": True, "file": clean, "lock": existing, "error": f"Locked by {existing.get('author')}"}
        info = {
            "author": norm_author,
            "color": color or "#3b82f6",
            "ts": time.strftime("%Y-%m-%d %H:%M"),
        }
        locks[clean] = info
        _write_json(p, {"locks": locks})
        return {"locked": True, "file": clean, "lock": info}


# ------------------------------------------------------------------
# 5. Live Presence Tracking & SSE Event Broker
# ------------------------------------------------------------------
def heartbeat(project_name: str, client_id: str, author: str, color: str, active_file: str = "") -> List[dict]:
    now = time.time()
    cid = (client_id or "").strip()[:40] or secrets.token_hex(4)
    with _PRESENCE_LOCK:
        room = _PRESENCE.setdefault(project_name, {})
        stale = [k for k, v in room.items() if now - v.get("seen", 0) > PRESENCE_TTL_S]
        for k in stale:
            del room[k]
        if cid not in room and len(room) >= MAX_PRESENCE_PER_PROJECT:
            oldest = min(room.items(), key=lambda kv: kv[1].get("seen", 0))[0]
            del room[oldest]
        room[cid] = {
            "id": cid,
            "client_id": cid,
            "author": (author or "Guest").strip()[:40],
            "color": color or "#3b82f6",
            "file": _norm_rel(active_file)[:120],
            "seen": now,
        }
        return list(room.values())


def get_presence(project_name: str) -> List[dict]:
    now = time.time()
    with _PRESENCE_LOCK:
        room = _PRESENCE.get(project_name)
        if not room:
            return []
        stale = [k for k, v in room.items() if now - v.get("seen", 0) > PRESENCE_TTL_S]
        for k in stale:
            del room[k]
        if not room:
            _PRESENCE.pop(project_name, None)
            return []
        return list(room.values())


class EventBroker:
    """In-memory per-project Server-Sent Events fan-out broker."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: Dict[str, List[queue.Queue]] = {}

    def subscribe(self, project_name: str) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=64)
        with self._lock:
            self._subs.setdefault(project_name, []).append(q)
        return q

    def unsubscribe(self, project_name: str, q: queue.Queue) -> None:
        with self._lock:
            lst = self._subs.get(project_name)
            if lst is not None and q in lst:
                lst.remove(q)
                if not lst:
                    self._subs.pop(project_name, None)

    def publish(self, project_name: str, event_type: str, payload: dict) -> None:
        msg = json.dumps({"type": event_type, "data": payload, "ts": int(time.time() * 1000)})
        with self._lock:
            subs = list(self._subs.get(project_name, []))
        for q in subs:
            try:
                q.put_nowait(msg)
            except queue.Full:
                pass


BROKER = EventBroker()


presence_heartbeat = heartbeat
