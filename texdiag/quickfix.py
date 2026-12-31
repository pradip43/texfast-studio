"""Deterministic, zero-AI rule-based LaTeX quick-fix patch generators returning unified diffs."""
from dataclasses import dataclass, asdict
import difflib
import re
from typing import List, Optional, Tuple

from .models import Diagnostic

# Strict standard macro -> single clean package name (never guesses obscure packages)
from .log_explainer import MACRO_PACKAGES, ENV_PACKAGES

# Reuse canonical macro -> package map (strip " or ..." / "/..." hints to single package name)
PACKAGE_FOR_MACRO = {
    k: v.split(" or ")[0].split("/")[0].strip()
    for k, v in MACRO_PACKAGES.items()
}
PACKAGE_FOR_ENV = dict(ENV_PACKAGES)

TEXT_MATH_MACROS = (
    r"\cdot", r"\times", r"\pm", r"\mp", r"\approx", r"\neq", r"\leq", r"\geq",
    r"\alpha", r"\beta", r"\gamma", r"\delta", r"\theta", r"\lambda", r"\mu", r"\sigma", r"\omega",
)


@dataclass(frozen=True)
class QuickFix:
    code: str
    title: str
    description: str
    file: str
    diff: str
    new_text: str
    safe_auto: bool = False  # Always False: require explicit user approval before applying
    raw_new_text: str = ""
    raw_diff: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _unified(old_text: str, new_text: str, filename: str) -> str:
    return "".join(
        difflib.unified_diff(
            old_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )

def _sanitize_comment_reason(reason: str) -> str:
    cleaned = re.sub(r"[\r\n]+", " ", str(reason or "")).strip()
    return cleaned[:100]


def make_non_destructive(old_text: str, new_text: str, reason: str = "") -> str:
    r"""
    Transform a patch so deleted or modified lines are commented out instead of erased.
    Pure insertions (like adding \usepackage{...}) are inserted cleanly without clutter.
    """
    if old_text == new_text:
        return new_text
    old_lines = old_text.splitlines(keepends=True)
    new_lines = new_text.splitlines(keepends=True)
    sm = difflib.SequenceMatcher(None, old_lines, new_lines)
    safe_reason = _sanitize_comment_reason(reason)
    header = f"% [TeXFast original | {safe_reason}]:\n" if safe_reason else "% [TeXFast original]:\n"
    out: List[str] = []

    def _comment_lines(chunk: List[str]) -> List[str]:
        res: List[str] = []
        for ln in chunk:
            body = ln.rstrip("\r\n")
            eol = ln[len(body):] or "\n"
            if body.strip() == "":
                res.append("%" + eol)
            elif body.lstrip().startswith("%"):
                res.append(ln if ln.endswith("\n") else ln + "\n")
            else:
                res.append(f"% {body}{eol}")
        return res

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.extend(old_lines[i1:i2])
        elif tag == "insert":
            out.extend(new_lines[j1:j2])
        elif tag == "delete":
            out.append(header)
            out.extend(_comment_lines(old_lines[i1:i2]))
        elif tag == "replace":
            out.append(header)
            out.extend(_comment_lines(old_lines[i1:i2]))
            out.extend(new_lines[j1:j2])
    return "".join(out)



def _strip_tex_comments(text: str) -> str:
    out = []
    for ln in text.splitlines():
        for i, ch in enumerate(ln):
            if ch == "%":
                bs = 0
                j = i - 1
                while j >= 0 and ln[j] == "\\":
                    bs += 1
                    j -= 1
                if bs % 2 == 0:
                    ln = ln[:i]
                    break
        out.append(ln)
    return "\n".join(out)


def _has_package(text: str, pkg: str) -> bool:
    active = _strip_tex_comments(text)
    return bool(re.search(rf"\\usepackage(?:\[[^\]]*\])?\{{[^}}]*\b{re.escape(pkg)}\b[^}}]*\}}", active))


def _insert_usepackage(text: str, pkg: str) -> Optional[str]:
    if _has_package(text, pkg):
        return None
    line_to_add = f"\\usepackage{{{pkg}}}\n"
    m_doc = re.search(r"(?m)^[ \t]*\\documentclass(?:\[[^\]]*\])?\{[^}]+\}[^\n]*\n", text)
    if m_doc:
        pos = m_doc.end()
        return text[:pos] + line_to_add + text[pos:]
    m_beg = re.search(r"\\begin\{document\}", text)
    if m_beg:
        pos = m_beg.start()
        return text[:pos] + line_to_add + text[pos:]
    return None


def _replace_line(text: str, line_no: int, transform) -> Optional[str]:
    lines = text.splitlines(keepends=True)
    if line_no < 1 or line_no > len(lines):
        return None
    old_ln = lines[line_no - 1]
    new_ln = transform(old_ln)
    if new_ln is None or new_ln == old_ln:
        return None
    lines[line_no - 1] = new_ln
    return "".join(lines)


def _detect_macro_from_diag(d: Diagnostic, text: str) -> str:
    m = re.search(r"(\\[A-Za-z@]+)", d.explanation)
    if m and m.group(1) in PACKAGE_FOR_MACRO:
        return m.group(1)
    if d.line:
        lines = text.splitlines()
        if 1 <= d.line <= len(lines):
            line = lines[d.line - 1]
            for mac in sorted(PACKAGE_FOR_MACRO, key=len, reverse=True):
                if re.search(rf"{re.escape(mac)}(?![A-Za-z@])", line):
                    return mac
    return ""


def _fix_missing_begin_document(text: str) -> Optional[str]:
    if "\\begin{document}" in text:
        return None
    lines = text.splitlines(keepends=True)
    insert_at = -1
    for idx, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("%"):
            continue
        if s.startswith((
            "\\documentclass", "\\usepackage", "\\RequirePackage",
            "\\newcommand", "\\renewcommand", "\\title", "\\author", "\\date",
            "\\graphicspath", "\\bibliographystyle", "\\setmainfont", "\\geometry",
        )):
            continue
        insert_at = idx
        break
    if insert_at == -1:
        return None
    lines.insert(insert_at, "\\begin{document}\n")
    return "".join(lines)


def _escape_ampersand_line(line: str) -> Optional[str]:
    # Escape only unescaped '&' outside comments
    comment_idx = -1
    for i, ch in enumerate(line):
        if ch == "%":
            bs = 0
            j = i - 1
            while j >= 0 and line[j] == "\\":
                bs += 1
                j -= 1
            if bs % 2 == 0:
                comment_idx = i
                break
    code = line[:comment_idx] if comment_idx >= 0 else line
    rest = line[comment_idx:] if comment_idx >= 0 else ""
    new_code = re.sub(r"(?<!\\)&", r"\\&", code)
    return new_code + rest


def _wrap_bare_math_macro(line: str) -> Optional[str]:
    for mac in TEXT_MATH_MACROS:
        pat = re.compile(rf"(?<!\$)({re.escape(mac)})(?![A-Za-z@\$])")
        if pat.search(line):
            # Avoid wrapping if line already has '$' math around it
            if line.count("$") >= 2:
                return None
            return pat.sub(r"$\1$", line, count=1)
    return None


def propose_fixes(text: str, diagnostics: List[Diagnostic], filename: str = "main.tex", preserve_original: bool = True) -> List[QuickFix]:
    """
    Generate safe, deterministic unified-diff QuickFix proposals from diagnostics.
    Never modifies files on disk; caller must verify on a temp copy and get user approval.
    """
    fixes: List[QuickFix] = []
    seen_keys = set()
    missing_begin_doc = ("\\begin{document}" not in text) and ("\\end{document}" in text)

    def _add(code: str, title: str, desc: str, new_text: Optional[str]):
        if not new_text or new_text == text:
            return
        dedupe = (code, title)
        if dedupe in seen_keys:
            return
        seen_keys.add(dedupe)
        raw_text = new_text
        raw_diff = _unified(text, raw_text, filename)
        final_text = make_non_destructive(text, raw_text, reason=title) if preserve_original else raw_text
        diff = _unified(text, final_text, filename)
        if diff:
            fixes.append(QuickFix(
                code=code,
                title=title,
                description=desc,
                file=filename,
                diff=diff,
                new_text=final_text,
                raw_new_text=raw_text,
                raw_diff=raw_diff,
            ))

    for d in diagnostics:
        # 1. Missing standard package for known undefined macro
        if d.code == "E_UNDEF_CMD":
            mac = _detect_macro_from_diag(d, text)
            pkg = PACKAGE_FOR_MACRO.get(mac, "")
            if pkg:
                nt = _insert_usepackage(text, pkg)
                _add(
                    f"FIX_ADD_PKG_{pkg.upper()}",
                    f"Add \\usepackage{{{pkg}}}",
                    f"Loads standard package '{pkg}' needed for '{mac}'.",
                    nt,
                )

        # 1b. Undefined environment (e.g. tcolorbox, tikzpicture, axis, wrapfigure, multicols)
        elif d.code in ("E_UNDEF_ENV", "E_LA_ERROR", "E_LATEX"):
            m_env = re.search(r"Environment ([A-Za-z0-9*]+) undefined", (d.message or "") + " " + (d.explanation or ""))
            if m_env:
                env_name = m_env.group(1)
                pkg = PACKAGE_FOR_ENV.get(env_name, "")
                if pkg:
                    nt = _insert_usepackage(text, pkg)
                    _add(
                        f"FIX_ADD_PKG_{pkg.upper()}",
                        f"Add \\usepackage{{{pkg}}}",
                        f"Loads standard package '{pkg}' needed for environment '{env_name}'.",
                        nt,
                    )

        # 2. Unescaped '&' in normal text
        elif d.code == "E_MISPLACED_AMP" and d.line:
            nt = _replace_line(text, d.line, _escape_ampersand_line)
            _add(
                "FIX_ESCAPE_AMP",
                f"Escape '&' as '\\&' on line {d.line}",
                "Replaces unescaped ampersand with '\\&' in text mode.",
                nt,
            )

        # 3. Mismatched \begin{A} ... \end{B}
        elif d.code in ("S_MISMATCHED_ENV", "E_MISMATCHED_ENV") and d.line:
            m = (
                re.search(r"\\begin\{([^}]+)\}.*closed by \\end\{([^}]+)\}", d.message)
                or re.search(r"Environment '([^']+)' was closed by '\\end\{([^}]+)\}'", d.explanation)
            )
            if m:
                open_env, close_env = m.group(1), m.group(2)
                if close_env == "document" and open_env != "document":
                    nt = _replace_line(
                        text, d.line,
                        lambda ln, o=open_env: f"\\end{{{o}}}\n" + ln
                    )
                    _add(
                        f"FIX_CLOSE_ENV_{open_env.upper()}",
                        f"Insert missing \\end{{{open_env}}} before \\end{{document}}",
                        f"Closes unclosed '\\begin{{{open_env}}}' without removing '\\end{{document}}'.",
                        nt,
                    )
                else:
                    # Check if closing tags are simply swapped (e.g. \end{table} then \end{tabular})
                    lines = text.splitlines(keepends=True)
                    swap_idx = None
                    if open_env != "document":
                        for k in range(d.line, min(len(lines), d.line + 4)):
                            if f"\\end{{{open_env}}}" in lines[k]:
                                swap_idx = k
                                break
                    if swap_idx is not None:
                        lines[d.line - 1], lines[swap_idx] = lines[swap_idx], lines[d.line - 1]
                        nt = "".join(lines)
                        _add(
                            "FIX_SWAP_END_ENVS",
                            f"Swap \\end{{{close_env}}} and \\end{{{open_env}}} (lines {d.line}/{swap_idx + 1})",
                            f"Fixes reversed closing order between '\\end{{{close_env}}}' and '\\end{{{open_env}}}'.",
                            nt,
                        )
                    else:
                        nt = _replace_line(
                            text, d.line,
                            lambda ln, o=open_env, c=close_env: ln.replace(f"\\end{{{c}}}", f"\\end{{{o}}}", 1)
                        )
                        _add(
                            "FIX_MISMATCHED_ENV",
                            f"Change \\end{{{close_env}}} to \\end{{{open_env}}} (line {d.line})",
                            f"Matches the open '\\begin{{{open_env}}}' environment.",
                            nt,
                        )

        # 4. Extra \end{env} with no opening \begin{env}
        elif d.code == "S_EXTRA_END_ENV" and d.line:
            m = re.search(r"\\end\{([^}]+)\}", d.message)
            env = m.group(1) if m else ""
            if env == "document" and missing_begin_doc:
                nt = _fix_missing_begin_document(text)
                _add(
                    "FIX_ADD_BEGIN_DOC",
                    "Insert missing \\begin{document}",
                    "Adds '\\begin{document}' right before the first body line instead of removing '\\end{document}'.",
                    nt,
                )
            elif env:
                nt = _replace_line(
                    text, d.line,
                    lambda ln, e=env: "" if ln.strip() == f"\\end{{{e}}}" else ln.replace(f"\\end{{{e}}}", "", 1)
                )
                _add(
                    "FIX_REMOVE_EXTRA_END",
                    f"Remove stray \\end{{{env}}} (line {d.line})",
                    f"Removes unmatched '\\end{{{env}}}' with no matching '\\begin{{{env}}}'.",
                    nt,
                )

        # 5. Unclosed \begin{env}
        elif d.code == "S_UNCLOSED_ENV":
            m = re.search(r"\\begin\{([^}]+)\}", d.message)
            env = m.group(1) if m else ""
            if env and env != "document":
                if "\\end{document}" in text:
                    nt = text.replace("\\end{document}", f"\\end{{{env}}}\n\\end{{document}}", 1)
                else:
                    nt = text.rstrip() + f"\n\\end{{{env}}}\n"
                _add(
                    f"FIX_CLOSE_ENV_{env.upper()}",
                    f"Insert missing \\end{{{env}}}",
                    f"Closes unclosed '\\begin{{{env}}}' before '\\end{{document}}'.",
                    nt,
                )

        # 6. Missing \begin{document}
        elif d.code == "E_MISSING_BEGIN_DOC":
            nt = _fix_missing_begin_document(text)
            _add(
                "FIX_ADD_BEGIN_DOC",
                "Insert missing \\begin{document}",
                "Adds '\\begin{document}' right before the first body line.",
                nt,
            )

        # 7. Bare math macro in text mode (e.g. \cdot)
        elif d.code == "E_MISSING_DOLLAR" and d.line:
            nt = _replace_line(text, d.line, _wrap_bare_math_macro)
            _add(
                "FIX_WRAP_MATH_MACRO",
                f"Wrap math symbol in $...$ on line {d.line}",
                "Encloses a bare math-only macro inside inline math delimiters without altering wording or numbers.",
                nt,
            )

    fixes.sort(key=lambda fx: 0 if fx.code == 'FIX_ADD_BEGIN_DOC' else 1)
    return fixes


def summarize_root_causes(diagnostics: List[Diagnostic], main_tex_text: str = "") -> List[dict]:
    """
    Group cascading LaTeX diagnostics by likely root-cause missing package or issue
    so both the UI and AI Assist see the real cause instead of 47 noisy symptoms.
    """
    from collections import Counter
    pkg_counts: Counter = Counter()
    pkg_examples = {}
    for d in diagnostics:
        if d.severity != "error" or d.code not in ("E_UNDEF_CMD", "E_UNDEF_ENV", "E_LA_ERROR", "E_LATEX"):
            continue
        blob = f"{d.message or ''} {d.explanation or ''}"
        # Check macro mentions only on actual undefined-command errors
        if d.code == "E_UNDEF_CMD":
            for mac in re.findall(r"\\[A-Za-z@]+", blob):
                pkg = PACKAGE_FOR_MACRO.get(mac)
                if pkg and not (main_tex_text and _has_package(main_tex_text, pkg)):
                    pkg_counts[pkg] += 1
                    pkg_examples.setdefault(pkg, set()).add(mac)
        # Check environment undefined
        m_env = re.search(r"Environment ([A-Za-z0-9*]+) undefined", blob)
        if m_env:
            pkg = PACKAGE_FOR_ENV.get(m_env.group(1))
            if pkg and not (main_tex_text and _has_package(main_tex_text, pkg)):
                pkg_counts[pkg] += 1
                pkg_examples.setdefault(pkg, set()).add(f"\\begin{{{m_env.group(1)}}}")
    results = []
    for pkg, count in pkg_counts.most_common(5):
        results.append({
            "kind": "missing_package",
            "package": pkg,
            "count": count,
            "examples": sorted(pkg_examples.get(pkg, set()))[:5],
            "summary": f"Likely missing \\usepackage{{{pkg}}} ({count} related error(s): {', '.join(sorted(pkg_examples.get(pkg, set()))[:4])})",
        })
    return results
