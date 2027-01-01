"""Hardened Docker-sandboxed TeX compilation command builder (for multi-user servers).

LaTeX is Turing-complete: on a shared server, untrusted .tex files must never run
directly inside the web app container. This module constructs a locked-down
`docker run` invocation with:
- disposable container (--rm)
- zero network access (--network=none)
- read-only root filesystem (--read-only) + small /tmp tmpfs
- strict CPU, memory, and process limits (anti-DoS / anti-forkbomb)
- dropped Linux capabilities & no-new-privileges
- non-root execution (1000:1000)
- forced -no-shell-escape (and --safer for LuaLaTeX)
"""
from __future__ import annotations

from pathlib import Path
import shutil
from typing import List

DEFAULT_IMAGE = "texfast-compile:latest"


def is_docker_available() -> bool:
    return shutil.which("docker") is not None


def build_sandboxed_compile_cmd(
    build_dir: Path,
    main_rel: str,
    engine: str = "pdflatex",
    image: str = DEFAULT_IMAGE,
    memory: str = "512m",
    cpus: str = "1.0",
    pids_limit: int = 64,
    uid_gid: str = "1000:1000",
    allowed_root: Path | None = None,
) -> List[str]:
    eng = engine if engine in ("pdflatex", "xelatex", "lualatex") else "pdflatex"
    eng_flag = f"-{eng}" if eng != "pdflatex" else "-pdf"
    extra_opt = " --safer" if eng == "lualatex" else ""
    latexmk_opt = f"-{eng}= {eng} -no-shell-escape -interaction=nonstopmode -file-line-error{extra_opt} %O %S"
    safe_main = (main_rel or "main.tex").replace("\\", "/").strip()
    while safe_main.startswith("./"):
        safe_main = safe_main[2:]
    if not safe_main or safe_main.startswith("-") or ".." in safe_main.split("/") or safe_main.startswith("/"):
        raise ValueError(f"Unsafe main TeX path for sandbox compile: {main_rel!r}")

    resolved_build = build_dir.resolve()
    if allowed_root is not None:
        root_resolved = allowed_root.resolve()
        if not resolved_build.is_relative_to(root_resolved):
            raise PermissionError(f"Build directory escapes allowed root: {resolved_build}")

    return [
        "docker", "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--tmpfs", "/tmp:size=128m,noexec,nosuid",
        f"--memory={memory}",
        f"--cpus={cpus}",
        f"--pids-limit={pids_limit}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        f"--user={uid_gid}",
        "-v", f"{resolved_build}:/work:rw",
        "-w", "/work",
        image,
        "latexmk",
        "-norc",
        eng_flag,
        "-no-shell-escape",
        "-interaction=nonstopmode",
        "-file-line-error",
        "-halt-on-error",
        f"-{eng}={latexmk_opt.split('=', 1)[1].strip()}",
        safe_main,
    ]
