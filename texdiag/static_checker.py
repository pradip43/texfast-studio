"""Fast, pure-Python static LaTeX checker (no TeX run, no AI)."""
from pathlib import Path
import re
import shutil
import subprocess
from typing import Dict, List, Optional, Set, Tuple

from .models import Diagnostic

SKIP_DIRS = {".git", ".aura_backups", ".build", ".build_history", ".collab", ".trash", "__pycache__"}
VERBATIM_ENVS = {"verbatim", "verbatim*", "lstlisting", "minted", "comment"}

ENV_RE = re.compile(r"\\(begin|end)\{([^}]+)\}")
LABEL_RE = re.compile(r"\\label\{([^}]+)\}")
REF_RE = re.compile(r"\\(?:eq|page|c|C|auto|name)?ref\*?\{([^}]+)\}")
CITE_RE = re.compile(r"\\(?:cite|citep|citet|citealp|citealt|parencite|textcite|autocite)\*?(?:\[[^\]]*\])*\{([^}]+)\}")
BIB_KEY_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)")
VERB_RE = re.compile(r"\\verb\*?(.)(?:(?!\1).)*\1")


def _strip_comment_preserve_len(line: str) -> str:
    """Replace unescaped % comment to end-of-line, preserving column positions."""
    for i, ch in enumerate(line):
        if ch == "%":
            bs = 0
            j = i - 1
            while j >= 0 and line[j] == "\\":
                bs += 1
                j -= 1
            if bs % 2 == 0:
                return line[:i]
    return line


def _iter_code_lines(text: str):
    """Yield (1-based line_no, code_without_comments_or_verbatim)."""
    in_verb_env: Optional[str] = None
    for line_no, raw in enumerate(text.splitlines(), start=1):
        clean = _strip_comment_preserve_len(raw)
        if in_verb_env:
            end_tok = f"\\end{{{in_verb_env}}}"
            end_idx = clean.find(end_tok)
            if end_idx != -1:
                after = clean[end_idx + len(end_tok):]
                in_verb_env = None
                if after.strip():
                    yield line_no, VERB_RE.sub("", after)
            continue
        m_beg = re.search(r"\\begin\{([^}]+)\}", clean)
        if m_beg and m_beg.group(1) in VERBATIM_ENVS:
            end_tok = f"\\end{{{m_beg.group(1)}}}"
            end_idx = clean.find(end_tok, m_beg.end())
            before = clean[:m_beg.start()]
            if end_idx == -1:
                in_verb_env = m_beg.group(1)
                yield line_no, VERB_RE.sub("", before)
            else:
                after = clean[end_idx + len(end_tok):]
                yield line_no, VERB_RE.sub("", before + after)
            continue
        # Strip inline \verb|...| so braces/$ inside verbatim text never trigger false positives
        clean = VERB_RE.sub("", clean)
        yield line_no, clean


def check_static(text: str, filename: str = "main.tex") -> List[Diagnostic]:
    """Check a single LaTeX buffer for unmatched braces, environments, and math delimiters."""
    diags: List[Diagnostic] = []
    brace_stack: List[int] = []
    env_stack: List[Tuple[str, int]] = []
    bracket_math_stack: List[int] = []  # \[ ... \]
    paren_math_stack: List[int] = []    # \( ... \)
    inline_dollar_open: Optional[int] = None
    display_dollar_open: Optional[int] = None

    for line_no, code in _iter_code_lines(text):
        # 1. Environment stack
        for m in ENV_RE.finditer(code):
            kind, env = m.group(1), m.group(2).strip()
            if env in VERBATIM_ENVS:
                continue
            if kind == "begin":
                env_stack.append((env, line_no))
            else:
                if not env_stack:
                    diags.append(Diagnostic(
                        severity="error",
                        code="S_EXTRA_END_ENV",
                        file=filename,
                        line=line_no,
                        message=f"Unexpected \\end{{{env}}} with no matching \\begin{{{env}}}.",
                        explanation=f"Found \\end{{{env}}} when no environment is currently open.",
                        suggestion=f"Remove the extra \\end{{{env}}} or add the missing \\begin{{{env}}}.",
                        source="static",
                    ))
                elif env_stack[-1][0] != env:
                    open_env, open_ln = env_stack.pop()
                    diags.append(Diagnostic(
                        severity="error",
                        code="S_MISMATCHED_ENV",
                        file=filename,
                        line=line_no,
                        message=f"\\begin{{{open_env}}} (line {open_ln}) closed by \\end{{{env}}}.",
                        explanation="Environments must be closed in reverse order of opening.",
                        suggestion=f"Change \\end{{{env}}} to \\end{{{open_env}}}, or close {open_env} before {env}.",
                        source="static",
                    ))
                else:
                    env_stack.pop()

        # 2. Braces + math delimiters (skip escaped characters like \{, \}, \$)
        i = 0
        n = len(code)
        while i < n:
            ch = code[i]
            if ch == "\\":
                if i + 1 < n:
                    nxt = code[i + 1]
                    if nxt == "[":
                        bracket_math_stack.append(line_no)
                    elif nxt == "]":
                        if not bracket_math_stack:
                            diags.append(Diagnostic(
                                severity="error",
                                code="S_EXTRA_CLOSE_BRACKET_MATH",
                                file=filename,
                                line=line_no,
                                message="Unexpected \\] with no matching \\[.",
                                explanation="Display math closing delimiter \\] appeared without an opening \\[.",
                                suggestion="Remove \\] or add a matching \\[ earlier.",
                                source="static",
                            ))
                        else:
                            bracket_math_stack.pop()
                    elif nxt == "(":
                        paren_math_stack.append(line_no)
                    elif nxt == ")":
                        if not paren_math_stack:
                            diags.append(Diagnostic(
                                severity="error",
                                code="S_EXTRA_CLOSE_PAREN_MATH",
                                file=filename,
                                line=line_no,
                                message="Unexpected \\) with no matching \\(.",
                                explanation="Inline math closing delimiter \\) appeared without an opening \\(.",
                                suggestion="Remove \\) or add a matching \\( earlier.",
                                source="static",
                            ))
                        else:
                            paren_math_stack.pop()
                    # Skip escaped character (handles \\, \{, \}, \$, etc.)
                    i += 2
                    continue
                i += 1
                continue

            if ch == "{":
                brace_stack.append(line_no)
            elif ch == "}":
                if not brace_stack:
                    diags.append(Diagnostic(
                        severity="error",
                        code="S_EXTRA_CLOSE_BRACE",
                        file=filename,
                        line=line_no,
                        message="Unmatched closing brace '}'.",
                        explanation="More closing braces '}' than opening braces '{' were found.",
                        suggestion="Remove the extra '}' or add the missing opening '{'.",
                        source="static",
                    ))
                else:
                    brace_stack.pop()
            elif ch == "$":
                if i + 1 < n and code[i + 1] == "$":
                    if display_dollar_open is None:
                        display_dollar_open = line_no
                    else:
                        display_dollar_open = None
                    i += 2
                    continue
                if inline_dollar_open is None:
                    inline_dollar_open = line_no
                else:
                    inline_dollar_open = None
            i += 1

    for open_ln in brace_stack:
        diags.append(Diagnostic(
            severity="error",
            code="S_UNCLOSED_BRACE",
            file=filename,
            line=open_ln,
            message="Unclosed opening brace '{'.",
            explanation=f"The brace opened on line {open_ln} is never closed.",
            suggestion="Add a matching '}' where the command or group should end.",
            source="static",
        ))

    for env, open_ln in env_stack:
        diags.append(Diagnostic(
            severity="error",
            code="S_UNCLOSED_ENV",
            file=filename,
            line=open_ln,
            message=f"Unclosed environment \\begin{{{env}}}.",
            explanation=f"\\begin{{{env}}} on line {open_ln} has no matching \\end{{{env}}}.",
            suggestion=f"Add \\end{{{env}}} after the environment content.",
            source="static",
        ))

    if inline_dollar_open is not None:
        diags.append(Diagnostic(
            severity="error",
            code="S_UNCLOSED_INLINE_MATH",
            file=filename,
            line=inline_dollar_open,
            message="Unclosed inline math delimiter '$'.",
            explanation=f"An odd number of '$' signs leaves inline math open starting at line {inline_dollar_open}.",
            suggestion="Add a closing '$' or escape literal dollar signs as '\\$'.",
            source="static",
        ))

    if display_dollar_open is not None:
        diags.append(Diagnostic(
            severity="error",
            code="S_UNCLOSED_DISPLAY_MATH",
            file=filename,
            line=display_dollar_open,
            message="Unclosed display math delimiter '$$'.",
            explanation=f"Display math opened on line {display_dollar_open} with '$$' is never closed.",
            suggestion="Add a closing '$$' (or prefer \\[ ... \\] for clearer error messages).",
            source="static",
        ))

    for ln in bracket_math_stack:
        diags.append(Diagnostic(
            severity="error",
            code="S_UNCLOSED_BRACKET_MATH",
            file=filename,
            line=ln,
            message="Unclosed display math delimiter '\\['.",
            explanation=f"Display math opened on line {ln} with '\\[' has no matching '\\]'.",
            suggestion="Add a closing '\\]'.",
            source="static",
        ))

    for ln in paren_math_stack:
        diags.append(Diagnostic(
            severity="error",
            code="S_UNCLOSED_PAREN_MATH",
            file=filename,
            line=ln,
            message="Unclosed inline math delimiter '\\('.",
            explanation=f"Inline math opened on line {ln} with '\\(' has no matching '\\)'.",
            suggestion="Add a closing '\\)'.",
            source="static",
        ))

    return diags


def check_project_refs(project_root: Path) -> List[Diagnostic]:
    """Scan all .tex and .bib files for duplicate labels, missing \\ref targets, and missing \\cite keys."""
    diags: List[Diagnostic] = []
    labels: Dict[str, List[Tuple[str, int]]] = {}
    refs: List[Tuple[str, str, int]] = []
    cites: List[Tuple[str, str, int]] = []
    bib_keys: Set[str] = set()
    has_bib_file = False

    for f in sorted(project_root.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(project_root)
        if any(p in SKIP_DIRS for p in rel.parts):
            continue
        suf = f.suffix.lower()
        if suf == ".bib":
            has_bib_file = True
            txt = f.read_text(encoding="utf-8", errors="replace")
            for m in BIB_KEY_RE.finditer(txt):
                if m.group(1).lower() in ("comment", "string", "preamble"):
                    continue
                bib_keys.add(m.group(2).strip())
        elif suf == ".tex":
            txt = f.read_text(encoding="utf-8", errors="replace")
            rel_s = str(rel)
            for line_no, code in _iter_code_lines(txt):
                for m in LABEL_RE.finditer(code):
                    key = m.group(1).strip()
                    labels.setdefault(key, []).append((rel_s, line_no))
                for m in REF_RE.finditer(code):
                    for part in m.group(1).split(","):
                        key = part.strip()
                        if key:
                            refs.append((key, rel_s, line_no))
                for m in CITE_RE.finditer(code):
                    for part in m.group(1).split(","):
                        key = part.strip()
                        if key:
                            cites.append((key, rel_s, line_no))

    # Duplicate labels
    for key, locs in labels.items():
        if len(locs) > 1:
            first_f, first_ln = locs[0]
            for f_s, ln in locs[1:]:
                diags.append(Diagnostic(
                    severity="warning",
                    code="S_DUPLICATE_LABEL",
                    file=f_s,
                    line=ln,
                    message=f"Duplicate \\label{{{key}}} (also defined at {first_f}:{first_ln}).",
                    explanation="Multiple identical labels cause \\ref to jump to the wrong section or figure.",
                    suggestion=f"Rename one of the '\\label{{{key}}}' entries to be unique.",
                    source="static",
                ))

    # Missing refs
    for key, f_s, ln in refs:
        if key not in labels:
            diags.append(Diagnostic(
                severity="warning",
                code="S_MISSING_LABEL",
                file=f_s,
                line=ln,
                message=f"Reference to undefined label '{key}'.",
                explanation=f"No \\label{{{key}}} was found in any .tex file in this project.",
                suggestion=f"Check spelling of '{key}' or add \\label{{{key}}} to the target section/figure/equation.",
                source="static",
            ))

    # Missing citations (only if project actually has .bib files)
    if has_bib_file:
        for key, f_s, ln in cites:
            if key not in bib_keys:
                diags.append(Diagnostic(
                    severity="warning",
                    code="S_MISSING_CITE",
                    file=f_s,
                    line=ln,
                    message=f"Citation key '{key}' not found in project .bib files.",
                    explanation=f"Key '{key}' is cited here but missing from all scanned .bib files.",
                    suggestion=f"Verify the exact BibTeX key or add the verified entry for '{key}' to your .bib file.",
                    source="static",
                ))

    return diags


def run_chktex(tex_path: Path, cwd: Optional[Path] = None, timeout: int = 15) -> List[Diagnostic]:
    """Run optional chktex linter if installed. Returns [] cleanly if unavailable."""
    if not shutil.which("chktex") or not tex_path.exists():
        return []
    cmd = ["chktex", "-q", "-v0", "-f", "%f:%l:%k:%n:%m\n", str(tex_path.resolve())]
    try:
        r = subprocess.run(cmd, cwd=cwd or tex_path.parent, capture_output=True, text=True, errors="replace", timeout=timeout)
    except Exception:
        return []
    diags: List[Diagnostic] = []
    for line in (r.stdout or "").splitlines():
        parts = line.split(":", 4)
        if len(parts) != 5:
            continue
        fpath, lno, kind, num, msg = parts
        sev = "error" if kind.lower().startswith("err") else "warning"
        try:
            ln = int(lno)
        except ValueError:
            ln = None
        diags.append(Diagnostic(
            severity=sev,
            code=f"CHKTEX_{num}",
            file=fpath,
            line=ln,
            message=msg.strip(),
            explanation="Reported by chktex static linter.",
            suggestion="Review the flagged LaTeX style/syntax issue on this line.",
            source="chktex",
        ))
    return diags
