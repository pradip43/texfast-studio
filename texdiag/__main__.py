"""CLI entry point for texdiag: python3 -m texdiag check|explain|fix <path>."""
import argparse
import json
from pathlib import Path

from . import check_project_refs, check_static, explain_log, propose_fixes, run_chktex
from .static_checker import SKIP_DIRS


def _print_diags(diags, as_json: bool):
    if as_json:
        print(json.dumps([d.to_dict() for d in diags], indent=2))
        return
    if not diags:
        print("No issues found.")
        return
    for d in diags:
        loc = f"{d.file}:{d.line}" if d.line else d.file
        print(f"[{d.severity.upper()}] {d.code} ({loc}) {d.message}")
        print(f"  Why: {d.explanation}")
        print(f"  Fix: {d.suggestion}")


def main():
    ap = argparse.ArgumentParser(prog="texdiag", description="Pure-Python LaTeX static checker, log explainer & quick-fix diffs")
    ap.add_argument("--json", action="store_true", help="Output JSON")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_chk = sub.add_parser("check", help="Run static checks on a .tex file or project directory")
    p_chk.add_argument("path")
    p_chk.add_argument("--chktex", action="store_true", help="Also run chktex if installed")

    p_exp = sub.add_parser("explain", help="Parse and explain a LaTeX .log file")
    p_exp.add_argument("log_file")
    p_exp.add_argument("--default-file", default="main.tex")

    p_fix = sub.add_parser("fix", help="Propose read-only unified-diff quick fixes for a .tex file")
    p_fix.add_argument("tex_file")
    p_fix.add_argument("--log", default="", help="Optional .log file from last compile")

    args = ap.parse_args()
    if args.cmd == "check":
        target = Path(args.path).expanduser().resolve()
        diags = []
        if target.is_dir():
            for f in sorted(target.rglob("*.tex")):
                if any(p in SKIP_DIRS for p in f.relative_to(target).parts):
                    continue
                diags.extend(check_static(f.read_text(encoding="utf-8", errors="replace"), str(f.relative_to(target))))
            diags.extend(check_project_refs(target))
        else:
            diags.extend(check_static(target.read_text(encoding="utf-8", errors="replace"), target.name))
            if args.chktex:
                diags.extend(run_chktex(target))
        _print_diags(diags, args.json)
    elif args.cmd == "explain":
        lp = Path(args.log_file).expanduser().resolve()
        diags = explain_log(lp.read_text(encoding="utf-8", errors="replace"), args.default_file)
        _print_diags(diags, args.json)
    elif args.cmd == "fix":
        tp = Path(args.tex_file).expanduser().resolve()
        tex = tp.read_text(encoding="utf-8", errors="replace")
        diags = check_static(tex, tp.name)
        if args.log:
            lp = Path(args.log).expanduser().resolve()
            diags.extend(explain_log(lp.read_text(encoding="utf-8", errors="replace"), tp.name))
        fixes = propose_fixes(tex, diags, tp.name)
        if args.json:
            print(json.dumps([fx.to_dict() for fx in fixes], indent=2))
        elif not fixes:
            print("No deterministic quick fixes proposed.")
        else:
            for fx in fixes:
                print(f"=== {fx.code}: {fx.title} ===")
                print(fx.description)
                print(fx.diff)


if __name__ == "__main__":
    main()
