"""Pure-Python Git & GitHub sync helper for TeXFast Studio v1.6.0.

Uses argument-list subprocess calls (shell=False) so user text can never inject
shell commands. Gives non-technical collaborators one-click Clone, Init, Pull,
Commit & Push, History, and a Merge Conflict Helper backed by GitHub Free
(unlimited teams & private repos, $0 forever).
"""
from __future__ import annotations

from pathlib import Path
import base64
import os
import re
import shutil
import stat
import subprocess
from typing import Dict, List

DEFAULT_GITIGNORE = """# TeXFast Studio build & local metadata (do not commit)
.build/
.build_history/
.trash/
.collab/
*.aux
*.bbl
*.blg
*.fdb_latexmk
*.fls
*.log
*.out
*.synctex.gz
*.toc
*.lof
*.lot
"""

_CONFLICT_RE = re.compile(
    r"^<{7}(?: [^\n]*)?\n(.*?)^={7}\n(.*?)^>{7}(?: [^\n]*)?\n?",
    re.MULTILINE | re.DOTALL,
)



def _token_file() -> Path:
    cfg = Path.home() / ".config" / "texfast-studio"
    return cfg / "github_token"


def save_token(token: str) -> Dict:
    clean = (token or "").strip()
    if not clean or any(ch.isspace() for ch in clean):
        return {"ok": False, "error": "Paste a valid GitHub Personal Access Token (no spaces)."}
    if len(clean) < 12:
        return {"ok": False, "error": "That token looks too short."}
    tf = _token_file()
    tf.parent.mkdir(parents=True, exist_ok=True)
    tf.write_text(clean, encoding="utf-8")
    try:
        os.chmod(tf, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    return {"ok": True, "connected": True, "method": "saved_token"}


def clear_token() -> Dict:
    tf = _token_file()
    if tf.exists():
        tf.unlink()
    return {"ok": True, "connected": False}


def _read_saved_token() -> str:
    tf = _token_file()
    if not tf.is_file():
        return ""
    try:
        return tf.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def auth_status() -> Dict:
    if _read_saved_token():
        return {"connected": True, "method": "saved_token", "label": "Connected via saved GitHub token"}
    if shutil.which("gh"):
        try:
            r = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True, timeout=5)
            if r.returncode == 0:
                return {"connected": True, "method": "gh_cli", "label": "Connected via GitHub CLI (gh)"}
        except Exception:
            pass
    return {"connected": False, "method": "none", "label": "Not signed in to GitHub yet"}


def _git_env() -> Dict[str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _git_auth_args(remote_url: str = "") -> List[str]:
    tok = _read_saved_token()
    if tok and (not remote_url or remote_url.lower().startswith("https://github.com/")):
        b64 = base64.b64encode(f"x-access-token:{tok}".encode("utf-8")).decode("ascii")
        return ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {b64}"]
    return []


def _friendly_git_error(raw: str) -> str:
    msg = (raw or "").strip()
    low = msg.lower()
    if "could not read username" in low or "authentication failed" in low or "terminal prompts disabled" in low:
        return "GitHub sign-in needed. Click 'Connect GitHub' in the Collaborate panel (no terminal needed)."
    if "repository not found" in low:
        return "Repo not found or you don't have access yet. Make sure the owner invited your GitHub account."
    if "permission" in low and "denied" in low:
        return "Permission denied. Ask the repo owner to invite you as a collaborator, or reconnect your GitHub token."
    return msg or "Git command failed."


def git_available() -> bool:
    return shutil.which("git") is not None


def _run_git(project_dir: Path, args: List[str], timeout_s: int = 30, auth_url: str = "") -> subprocess.CompletedProcess:
    prefix = _git_auth_args(auth_url) if auth_url else []
    return subprocess.run(
        ["git", *prefix, *args],
        cwd=str(project_dir),
        capture_output=True,
        text=True,
        env=_git_env(),
        timeout=timeout_s,
    )


def _validate_remote_url(url: str) -> str:
    clean = (url or "").strip()
    if not clean:
        raise ValueError("Repository URL cannot be empty.")
    if clean.startswith("-") or any(c.isspace() or c == "\x00" for c in clean):
        raise ValueError("Invalid repository URL.")
    if not re.match(r"^(https://|git@[A-Za-z0-9._-]+:)", clean):
        raise ValueError("Only https:// or git@ SSH repository URLs are allowed.")
    return clean


def suggest_repo_name(url: str) -> str:
    clean = (url or "").strip().rstrip("/")
    tail = clean.split("/")[-1].split(":")[-1]
    if tail.endswith(".git"):
        tail = tail[:-4]
    tail = re.sub(r"[^A-Za-z0-9._-]+", "_", tail).strip("._-")
    return tail or "cloned_project"


def list_conflicts(project_dir: Path) -> List[Dict]:
    if not (project_dir / ".git").is_dir() or not git_available():
        return []
    r = _run_git(project_dir, ["diff", "--name-only", "--diff-filter=U"])
    if r.returncode != 0:
        return []
    results: List[Dict] = []
    root = project_dir.resolve()
    for rel in [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]:
        fp = (root / rel).resolve()
        if not fp.is_relative_to(root) or not fp.is_file():
            continue
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        blocks = list(_CONFLICT_RE.finditer(text))
        preview = ""
        if blocks:
            b = blocks[0]
            ours = b.group(1).strip().splitlines()[:2]
            theirs = b.group(2).strip().splitlines()[:2]
            preview = f"Mine: {' / '.join(ours)} | Theirs: {' / '.join(theirs)}"
        results.append({
            "path": rel,
            "blocks": len(blocks),
            "preview": preview[:220],
        })
    return results


def resolve_conflict_text(text: str, strategy: str) -> tuple[str, int]:
    """Resolve standard Git conflict markers in memory.

    Strategies: 'ours' (Keep Mine), 'theirs' (Keep Theirs), 'both' (Keep Both).
    Returns (resolved_text, num_blocks_resolved).
    """
    strat = (strategy or "").strip().lower()
    if strat not in {"ours", "theirs", "both"}:
        raise ValueError("Strategy must be 'ours', 'theirs', or 'both'.")
    count = 0

    def _repl(match: re.Match) -> str:
        nonlocal count
        count += 1
        ours, theirs = match.group(1), match.group(2)
        if strat == "ours":
            return ours
        if strat == "theirs":
            return theirs
        # Keep both cleanly with newline boundary if needed
        if ours and not ours.endswith("\n"):
            ours += "\n"
        return ours + theirs

    resolved = _CONFLICT_RE.sub(_repl, text)
    return resolved, count


def resolve_conflict(project_dir: Path, rel_path: str, strategy: str) -> Dict:
    if not (project_dir / ".git").is_dir():
        return {"ok": False, "error": "Not a Git repository."}
    rel = (rel_path or "").strip().replace("\\", "/")
    parts = [p for p in Path(rel).parts if p not in ("", ".")]
    if not rel or "\x00" in rel or not parts or rel.startswith("/") or ".." in parts:
        return {"ok": False, "error": "Invalid file path."}
    if any(p in {".git", ".collab", ".build", ".build_history", ".trash"} for p in parts) or parts[-1].lower() in {".latexmkrc", "latexmkrc"}:
        return {"ok": False, "error": "Access to internal or executable config paths is blocked."}
    root = project_dir.resolve()
    fp = (root / rel).resolve()
    if not fp.is_relative_to(root) or not fp.is_file():
        return {"ok": False, "error": "File not found in project."}
    text = fp.read_text(encoding="utf-8", errors="replace")
    resolved, count = resolve_conflict_text(text, strategy)
    if count == 0:
        return {"ok": False, "error": "No Git conflict markers found in that file."}
    fp.write_text(resolved, encoding="utf-8")
    add_r = _run_git(project_dir, ["add", "--", rel])
    if add_r.returncode != 0:
        return {"ok": False, "error": (add_r.stderr or add_r.stdout).strip()}
    remaining = list_conflicts(project_dir)
    return {
        "ok": True,
        "path": rel,
        "strategy": strategy,
        "blocks_resolved": count,
        "remaining_conflicts": len(remaining),
    }


def status(project_dir: Path) -> Dict:
    if not git_available():
        return {"available": False, "is_repo": False, "error": "git is not installed on this system."}
    if not (project_dir / ".git").is_dir():
        return {
            "available": True,
            "is_repo": False,
            "branch": "",
            "remote": "",
            "changed": [],
            "changed_count": 0,
            "conflicts": 0,
            "conflict_files": [],
        }
    br = _run_git(project_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
    branch = br.stdout.strip() if br.returncode == 0 else "main"
    rm = _run_git(project_dir, ["remote", "get-url", "origin"])
    remote = rm.stdout.strip() if rm.returncode == 0 else ""
    st = _run_git(project_dir, ["status", "--porcelain"])
    changed = [ln.strip() for ln in st.stdout.splitlines() if ln.strip()] if st.returncode == 0 else []
    conflicts = list_conflicts(project_dir)
    return {
        "available": True,
        "is_repo": True,
        "branch": branch,
        "remote": remote,
        "changed": changed,
        "changed_count": len(changed),
        "conflicts": len(conflicts),
        "conflict_files": conflicts,
    }


def clone_repo(url: str, target_dir: Path, timeout_s: int = 120) -> Dict:
    if not git_available():
        return {"ok": False, "error": "git is not installed on this system."}
    clean = _validate_remote_url(url)
    if target_dir.exists():
        return {"ok": False, "error": f"Project '{target_dir.name}' already exists."}
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        ["git", *_git_auth_args(clean), "clone", "--", clean, str(target_dir)],
        capture_output=True,
        text=True,
        env=_git_env(),
        timeout=timeout_s,
    )
    if r.returncode != 0:
        if target_dir.exists() and not any(target_dir.iterdir()):
            shutil.rmtree(target_dir, ignore_errors=True)
        elif target_dir.exists():
            # Clean up partial git clone folder created by this failed call
            shutil.rmtree(target_dir, ignore_errors=True)
        return {"ok": False, "error": _friendly_git_error(r.stderr or r.stdout)}
    gi = target_dir / ".gitignore"
    if not gi.exists():
        gi.write_text(DEFAULT_GITIGNORE, encoding="utf-8")
    return {"ok": True, "name": target_dir.name, **status(target_dir)}


def init_repo(project_dir: Path, branch: str = "main") -> Dict:
    if not git_available():
        return {"ok": False, "error": "git is not installed."}
    gi = project_dir / ".gitignore"
    if not gi.exists():
        gi.write_text(DEFAULT_GITIGNORE, encoding="utf-8")
    if not (project_dir / ".git").is_dir():
        r = _run_git(project_dir, ["init", "-b", branch])
        if r.returncode != 0:
            r2 = _run_git(project_dir, ["init"])
            if r2.returncode != 0:
                return {"ok": False, "error": (r2.stderr or r2.stdout).strip()}
    return {"ok": True, **status(project_dir)}


def set_remote(project_dir: Path, url: str) -> Dict:
    clean = _validate_remote_url(url)
    if not (project_dir / ".git").is_dir():
        init_repo(project_dir)
    rm = _run_git(project_dir, ["remote", "get-url", "origin"])
    if rm.returncode == 0:
        r = _run_git(project_dir, ["remote", "set-url", "origin", clean])
    else:
        r = _run_git(project_dir, ["remote", "add", "origin", clean])
    if r.returncode != 0:
        return {"ok": False, "error": (r.stderr or r.stdout).strip()}
    return {"ok": True, "remote": clean}


def commit(
    project_dir: Path,
    message: str = "Update project",
    author_name: str = "",
    author_email: str = "",
    push: bool = False,
) -> Dict:
    if not (project_dir / ".git").is_dir():
        return {"ok": False, "error": "Initialize Git first."}
    conflicts = list_conflicts(project_dir)
    if conflicts:
        return {
            "ok": False,
            "conflicts": conflicts,
            "error": "Resolve merge conflicts before pushing.",
        }
    msg = (message or "Update project").strip()[:200]
    add_r = _run_git(project_dir, ["add", "-A"])
    if add_r.returncode != 0:
        return {"ok": False, "error": (add_r.stderr or add_r.stdout).strip()}

    st = _run_git(project_dir, ["status", "--porcelain"])
    has_changes = bool(st.stdout.strip())
    committed = False
    if has_changes:
        cmd = []
        clean_name = re.sub(r"[\r\n\x00]+", " ", author_name).strip()[:60]
        clean_email = re.sub(r"[\r\n\x00]+", "", author_email).strip()[:80]
        if clean_name:
            cmd += ["-c", f"user.name={clean_name}"]
        if clean_email:
            cmd += ["-c", f"user.email={clean_email}"]
        cmd += ["commit", "-m", msg]
        c_r = _run_git(project_dir, cmd)
        if c_r.returncode != 0:
            return {"ok": False, "error": (c_r.stderr or c_r.stdout).strip()}
        committed = True

    pushed = False
    push_note = ""
    if push:
        rm = _run_git(project_dir, ["remote", "get-url", "origin"])
        if rm.returncode != 0:
            return {"ok": committed, "committed": committed, "pushed": False, "error": "Add a GitHub repo URL before pushing."}
        br = _run_git(project_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
        branch = br.stdout.strip() if br.returncode == 0 else "main"
        if branch == "HEAD":
            return {"ok": False, "committed": committed, "pushed": False, "error": "Detached HEAD — switch to a branch before pushing."}
        remote_url = rm.stdout.strip()
        p_r = _run_git(project_dir, ["push", "-u", "origin", branch], timeout_s=60, auth_url=remote_url)
        if p_r.returncode != 0:
            return {
                "ok": False,
                "committed": committed,
                "pushed": False,
                "error": _friendly_git_error(p_r.stderr or p_r.stdout),
            }
        pushed = True
        push_note = f"Pushed to origin/{branch}"

    return {"ok": True, "committed": committed, "pushed": pushed, "note": push_note or ("Committed locally" if committed else "Nothing new to commit")}


def pull(project_dir: Path) -> Dict:
    if not (project_dir / ".git").is_dir():
        return {"ok": False, "error": "Initialize Git first."}
    rm = _run_git(project_dir, ["remote", "get-url", "origin"])
    if rm.returncode != 0:
        return {"ok": False, "error": "Add a GitHub repo URL before pulling."}
    remote_url = rm.stdout.strip()
    r = _run_git(project_dir, ["pull", "--no-rebase", "--no-edit"], timeout_s=60, auth_url=remote_url)
    if r.returncode != 0:
        conflicts = list_conflicts(project_dir)
        if conflicts:
            return {
                "ok": False,
                "conflicts": conflicts,
                "error": f"Merge conflict in {len(conflicts)} file(s). Pick Keep Mine, Keep Theirs, or Keep Both below.",
            }
        return {"ok": False, "error": _friendly_git_error(r.stderr or r.stdout)}
    return {"ok": True, "output": (r.stdout or "Already up to date.").strip()}


def history(project_dir: Path, limit: int = 15) -> List[Dict]:
    if not (project_dir / ".git").is_dir():
        return []
    lim = max(1, min(50, int(limit or 15)))
    r = _run_git(project_dir, ["log", f"-n{lim}", "--pretty=format:%h|%an|%ar|%s"])
    if r.returncode != 0:
        return []
    items = []
    for ln in r.stdout.splitlines():
        parts = ln.split("|", 3)
        if len(parts) == 4:
            items.append({"hash": parts[0], "author": parts[1], "when": parts[2], "message": parts[3]})
    return items
