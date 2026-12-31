"""Rule-based LaTeX / XeLaTeX / LuaLaTeX / BibTeX log parser and explainer (zero AI)."""
import re
from typing import List, Optional, Tuple

from .models import Diagnostic

# Known macro -> common package hints (never guesses blindly; only well-known standard packages)
MACRO_PACKAGES = {
    # Graphics & layout
    r"\includegraphics": "graphicx",
    r"\graphicspath": "graphicx",
    r"\rotatebox": "graphicx",
    r"\scalebox": "graphicx",
    r"\resizebox": "graphicx",
    r"\FloatBarrier": "placeins",
    r"\geometry": "geometry",
    r"\fancyhead": "fancyhdr",
    r"\fancyfoot": "fancyhdr",
    r"\lhead": "fancyhdr",
    r"\rhead": "fancyhdr",
    r"\cfoot": "fancyhdr",
    r"\setlist": "enumitem",
    r"\microtypesetup": "microtype",
    # Tables
    r"\toprule": "booktabs",
    r"\midrule": "booktabs",
    r"\bottomrule": "booktabs",
    r"\cmidrule": "booktabs",
    r"\multirow": "multirow",
    r"\rowcolor": "colortbl",
    r"\cellcolor": "colortbl",
    r"\columncolor": "colortbl",
    r"\tabularx": "tabularx",
    r"\longtable": "longtable",
    # Math & physics
    r"\mathbb": "amssymb",
    r"\mathfrak": "amssymb",
    r"\lesssim": "amssymb",
    r"\gtrsim": "amssymb",
    r"\mathcal": "amsmath/amsfonts",
    r"\text": "amsmath",
    r"\align": "amsmath",
    r"\eqref": "amsmath",
    r"\operatorname": "amsmath",
    r"\dfrac": "amsmath",
    r"\tfrac": "amsmath",
    r"\DeclarePairedDelimiter": "mathtools",
    r"\coloneqq": "mathtools",
    r"\bm": "bm",
    r"\dv": "physics",
    r"\pdv": "physics",
    r"\bra": "physics",
    r"\ket": "physics",
    r"\braket": "physics",
    r"\ev": "physics",
    r"\ce": "mhchem",
    r"\pu": "mhchem",
    # siunitx (all common v2 & v3 macros)
    r"\SI": "siunitx",
    r"\si": "siunitx",
    r"\SIrange": "siunitx",
    r"\SIlist": "siunitx",
    r"\qty": "siunitx",
    r"\unit": "siunitx",
    r"\num": "siunitx",
    r"\ang": "siunitx",
    r"\sisetup": "siunitx",
    r"\qtyrange": "siunitx",
    r"\numrange": "siunitx",
    r"\qtylist": "siunitx",
    r"\numlist": "siunitx",
    r"\qtyproduct": "siunitx",
    r"\complexqty": "siunitx",
    r"\complexnum": "siunitx",
    r"\DeclareSIUnit": "siunitx",
    # Color, TikZ, boxes, code
    r"\textcolor": "xcolor",
    r"\colorbox": "xcolor",
    r"\fcolorbox": "xcolor",
    r"\definecolor": "xcolor",
    r"\colorlet": "xcolor",
    r"\tikz": "tikz",
    r"\usetikzlibrary": "tikz",
    r"\pgfplotsset": "pgfplots",
    r"\usepgfplotslibrary": "pgfplots",
    r"\newtcolorbox": "tcolorbox",
    r"\tcbuselibrary": "tcolorbox",
    r"\lstset": "listings",
    r"\lstinline": "listings",
    r"\lstinputlisting": "listings",
    # References & citations
    r"\url": "hyperref or url",
    r"\href": "hyperref",
    r"\hypersetup": "hyperref",
    r"\autoref": "hyperref",
    r"\cref": "cleveref",
    r"\Cref": "cleveref",
    r"\citet": "natbib",
    r"\citep": "natbib",
    r"\citealp": "natbib",
    r"\printbibliography": "biblatex",
    r"\addbibresource": "biblatex",
    r"\parencite": "biblatex",
    r"\textcite": "biblatex",
    r"\autocite": "biblatex",
    # Floats, captions, strings
    r"\subfloat": "subfig",
    r"\subcaptionbox": "subcaption",
    r"\captionsetup": "caption",
    r"\StrLeft": "xstring",
    r"\StrRight": "xstring",
    r"\StrLen": "xstring",
    r"\StrMid": "xstring",
    r"\IfSubStr": "xstring",
    r"\faIcon": "fontawesome5",
}

ENV_PACKAGES = {
    "align": "amsmath",
    "align*": "amsmath",
    "aligned": "amsmath",
    "gather": "amsmath",
    "gather*": "amsmath",
    "multline": "amsmath",
    "multline*": "amsmath",
    "tikzpicture": "tikz",
    "axis": "pgfplots",
    "semilogyaxis": "pgfplots",
    "loglogaxis": "pgfplots",
    "tabularx": "tabularx",
    "longtable": "longtable",
    "multicols": "multicol",
    "wrapfigure": "wrapfig",
    "subfigure": "subcaption",
    "tcolorbox": "tcolorbox",
    "lstlisting": "listings",
    "algorithm": "algorithm",
    "algorithmic": "algpseudocode",
    "landscape": "pdflscape",
    "adjustbox": "adjustbox",
    "circuitikz": "circuitikz",
}

FILE_LINE_ERR_RE = re.compile(r"^([^:\s][^:]*?\.(?:tex|sty|cls|bib|ltx)):(\d+):\s*(.+)$")
BANG_ERR_RE = re.compile(r"^!\s*(.+)$")
LINE_NUM_RE = re.compile(r"^l\.(\d+)(?:\s+(.*))?$")
# Matches opening TeX log file token like "(./articles/student articles/foo.tex" or "(/usr/share/..."
OPEN_FILE_RE = re.compile(r"\((?:\"([^\"]+)\"|((?:\./|/|[A-Za-z]:\\)[^()\r\n]*?\.(?:tex|sty|cls|bib|ltx|cfg|def|fd)))")


def _update_file_stack(line: str, stack: List[str]) -> None:
    """
    Lightweight tracker for TeX's nested '(./file.tex ... )' log blocks.
    Handles nested parens inside log lines (like '(10pt too wide)') safely
    by pushing 'FILE:<path>' markers for real file opens and 'PAREN' for other '('.
    """
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "(":
            m = OPEN_FILE_RE.match(line, i)
            if m:
                fpath = (m.group(1) or m.group(2) or "").strip()
                stack.append(f"FILE:{fpath}")
                i = m.end()
                continue
            stack.append("PAREN")
        elif line[i] == ")" and stack:
            stack.pop()
        i += 1


def _active_file(stack: List[str], default_file: str) -> str:
    for item in reversed(stack):
        if item.startswith("FILE:"):
            return item[5:]
    return default_file


def _explain_error_message(msg: str, context_lines: List[str]) -> Tuple[str, str, str]:
    """Return (code, explanation, suggestion) for a TeX/LaTeX error message."""
    low = msg.lower()

    if "undefined control sequence" in low:
        macro = ""
        for ctx in context_lines:
            if ctx.startswith("l."):
                m = re.search(r"(\\[A-Za-z@]+)\s*$", ctx)
                if m:
                    macro = m.group(1)
                    break
        if macro in MACRO_PACKAGES:
            pkg = MACRO_PACKAGES[macro]
            return (
                "E_UNDEF_CMD",
                f"LaTeX does not recognize the command '{macro}'.",
                f"Add \\usepackage{{{pkg}}} to your preamble, or check for a typo in '{macro}'.",
            )
        return (
            "E_UNDEF_CMD",
            f"LaTeX encountered an unknown command{f' ({macro})' if macro else ''}.",
            "Check spelling/capitalization of the command, or load the package that defines it.",
        )

    m_env = re.search(r"Environment ([A-Za-z0-9*]+) undefined", msg)
    if m_env:
        env_name = m_env.group(1)
        if env_name in ENV_PACKAGES:
            pkg = ENV_PACKAGES[env_name]
            return (
                "E_UNDEF_ENV",
                f"LaTeX does not recognize the environment '{env_name}'.",
                f"Add \\usepackage{{{pkg}}} to your preamble to enable \\begin{{{env_name}}}.",
            )
        return (
            "E_UNDEF_ENV",
            f"LaTeX encountered an unknown environment '{env_name}'.",
            f"Check spelling of '{env_name}' or load the package that defines it.",
        )

    if "missing $ inserted" in low:
        return (
            "E_MISSING_DOLLAR",
            "A math-only symbol (like '_', '^', '\\frac', '\\alpha', '\\cdot') appeared in normal text mode.",
            "Wrap the expression in $...$ (or escape literal underscores as '\\_').",
        )

    if "bad math environment delimiter" in low:
        return (
            "E_BAD_MATH_DELIM",
            "Math mode delimiters are mismatched or nested (e.g. \\[ inside $...$ or extra \\]).",
            "Ensure each \\[, \\(, and $ closes cleanly without nesting incompatible delimiters.",
        )

    if "missing \\begin{document}" in low:
        return (
            "E_MISSING_BEGIN_DOC",
            "Printable text or an unexpected token appeared in the preamble before \\begin{document}.",
            "Move body text below \\begin{document} or check for stray characters in the preamble.",
        )

    if "runaway argument" in low:
        return (
            "E_RUNAWAY_ARG",
            "A command argument or group is missing its closing brace '}' before the paragraph/file ended.",
            "Look just above the reported line for an unclosed '{' in a command like \\caption{...} or \\textbf{...}.",
        )

    m_end = re.search(r"\\begin\{([^}]+)\}.*ended by \\end\{([^}]+)\}", msg)
    if m_end:
        b, e = m_end.group(1), m_end.group(2)
        return (
            "E_MISMATCHED_ENV",
            f"Environment '{b}' was closed by '\\end{{{e}}}' instead of '\\end{{{b}}}'.",
            f"Fix the nesting or change '\\end{{{e}}}' to '\\end{{{b}}}'.",
        )

    if "too many }'s" in low:
        return (
            "E_EXTRA_BRACE",
            "There is an extra closing brace '}' that does not match any opening '{'.",
            "Remove the redundant '}' on or just before this line.",
        )

    if "missing } inserted" in low:
        return (
            "E_MISSING_BRACE",
            "LaTeX expected a closing '}' before continuing.",
            "Add the missing '}' to close the active command or math subscript/superscript.",
        )

    if "extra alignment tab" in low:
        return (
            "E_EXTRA_AMP",
            "A tabular/array/align row has more '&' separators than declared columns.",
            "Add a column specifier (e.g. 'c', 'l', 'r') or remove the extra '&' in that row.",
        )

    if "misplaced alignment tab character &" in low:
        return (
            "E_MISPLACED_AMP",
            "An unescaped '&' appeared outside a table or align environment.",
            "Escape literal ampersands in text as '\\&'.",
        )

    m_file = re.search(r"File [`']([^'`]+)['`] not found", msg)
    if m_file:
        fname = m_file.group(1)
        if fname.endswith(".sty") or fname.endswith(".cls"):
            return (
                "E_MISSING_PKG",
                f"Required LaTeX package/class '{fname}' is not installed or not in the search path.",
                f"Install the TeX Live package providing '{fname}' (or copy the local .sty/.cls file into your project).",
            )
        return (
            "E_FILE_NOT_FOUND",
            f"Referenced file '{fname}' could not be found relative to the main .tex file.",
            f"Check the filename spelling, folder path, case sensitivity, and extension for '{fname}'.",
        )

    if "cannot proceed without the font" in low or ".woff2" in low:
        return (
            "E_WOFF2_FONT",
            "xdvipdfmx cannot embed a .woff2 web font selected by fontconfig.",
            "Use .otf/.ttf system fonts instead (or block /usr/share/fonts/woff/* in ~/.config/fontconfig/fonts.conf).",
        )

    if "font" in low and ("cannot be found" in low or "not loadable" in low):
        return (
            "E_FONT_NOT_FOUND",
            "The requested font is missing or incompatible with the active LaTeX engine.",
            "For custom system fonts use xelatex/lualatex with fontspec, and verify the font name via fc-list.",
        )

    if "illegal unit of measure" in low:
        return (
            "E_ILLEGAL_UNIT",
            "A length command expected a unit such as pt, mm, cm, in, em, or \\textwidth.",
            "Specify a valid unit (e.g. '10pt' or '0.8\\linewidth') instead of a bare number.",
        )

    if "dimension too large" in low:
        return (
            "E_DIM_TOO_LARGE",
            "A computed coordinate, plot value, or dimension exceeded TeX's maximum (~16383 pt).",
            "Scale down the figure/axis range or inspect TikZ/PGFPlots coordinates on this line.",
        )

    if "utf-8" in low or "unicode char" in low or "invalid utf-8" in low:
        return (
            "E_UNICODE",
            "A non-ASCII/Unicode character is unsupported by the current engine or font.",
            "Switch to xelatex or lualatex with a font covering the script (e.g. Noto Sans Devanagari for Nepali).",
        )

    if "emergency stop" in low or "fatal error occurred" in low:
        return (
            "E_FATAL",
            "LaTeX halted compilation because of an earlier unrecoverable error.",
            "Scroll up to the FIRST error above this line and fix that one first.",
        )

    return (
        "E_LATEX",
        "LaTeX reported a compilation error at this location.",
        "Inspect the reported file and line, and fix the first error before secondary ones.",
    )


def explain_log(log_text: str, default_file: str = "main.tex") -> List[Diagnostic]:
    """
    Parse TeX/LaTeX/XeLaTeX/LuaLaTeX/BibTeX log text into structured Diagnostics,
    tracking TeX's nested (./file.tex ... ) active-file stack for accurate child paths.
    Treats log text strictly as untrusted data (no code execution).
    """
    diags: List[Diagnostic] = []
    file_stack: List[str] = []
    lines = (log_text or "").splitlines()
    i = 0
    n = len(lines)

    while i < n:
        ln = lines[i]
        cur_file = _active_file(file_stack, default_file)

        # 1. -file-line-error format: path/to/file.tex:42: Undefined control sequence.
        m_fl = FILE_LINE_ERR_RE.match(ln)
        if m_fl:
            fpath, lnum_s, msg = m_fl.group(1), m_fl.group(2), m_fl.group(3).strip()
            ctx = lines[i + 1:i + 6]
            code, expl, sugg = _explain_error_message(msg, ctx)
            diags.append(Diagnostic(
                severity="error",
                code=code,
                file=fpath,
                line=int(lnum_s),
                message=msg,
                explanation=expl,
                suggestion=sugg,
                source="log",
            ))
            _update_file_stack(ln, file_stack)
            i += 1
            continue

        # 2. Classic ! error format
        m_b = BANG_ERR_RE.match(ln)
        if m_b:
            msg = m_b.group(1).strip()
            ctx = lines[i + 1:i + 6]
            line_no: Optional[int] = None
            for c in ctx:
                ml = LINE_NUM_RE.match(c)
                if ml:
                    line_no = int(ml.group(1))
                    break
            code, expl, sugg = _explain_error_message(msg, ctx)
            diags.append(Diagnostic(
                severity="error",
                code=code,
                file=cur_file,
                line=line_no,
                message=msg,
                explanation=expl,
                suggestion=sugg,
                source="log",
            ))
            i += 1
            continue

        # 3. xdvipdfmx fatal font errors (no leading !)
        if "xdvipdfmx:fatal:" in ln.lower():
            code, expl, sugg = _explain_error_message(ln, [])
            diags.append(Diagnostic(
                severity="error",
                code=code,
                file=cur_file,
                line=None,
                message=ln.strip(),
                explanation=expl,
                suggestion=sugg,
                source="log",
            ))
            i += 1
            continue

        # 4. Undefined citations
        m_uc = re.search(r"LaTeX Warning: Citation [`']([^'`]+)['`] on page \S+ undefined(?: on input line (\d+))?", ln)
        if m_uc:
            key = m_uc.group(1)
            lno = int(m_uc.group(2)) if m_uc.group(2) else None
            diags.append(Diagnostic(
                severity="warning",
                code="W_UNDEF_CITE",
                file=cur_file,
                line=lno,
                message=f"Citation '{key}' is undefined.",
                explanation=f"BibTeX/Biber did not supply an entry for '{key}' (or needs another compile pass).",
                suggestion=f"Run full latexmk build or verify '{key}' exists in your .bib file.",
                source="log",
            ))
            _update_file_stack(ln, file_stack)
            i += 1
            continue

        # 5. Undefined references
        m_ur = re.search(r"LaTeX Warning: Reference [`']([^'`]+)['`] on page \S+ undefined(?: on input line (\d+))?", ln)
        if m_ur:
            key = m_ur.group(1)
            lno = int(m_ur.group(2)) if m_ur.group(2) else None
            diags.append(Diagnostic(
                severity="warning",
                code="W_UNDEF_REF",
                file=cur_file,
                line=lno,
                message=f"Reference '{key}' is undefined.",
                explanation=f"LaTeX could not resolve \\ref{{{key}}} during this pass.",
                suggestion=f"Re-run latexmk (cross-references need 2 passes) or check \\label{{{key}}}.",
                source="log",
            ))
            _update_file_stack(ln, file_stack)
            i += 1
            continue

        # 6. Multiply-defined labels
        m_md = re.search(r"LaTeX Warning: Label [`']([^'`]+)['`] multiply defined", ln)
        if m_md:
            key = m_md.group(1)
            diags.append(Diagnostic(
                severity="warning",
                code="W_DUP_LABEL",
                file=cur_file,
                line=None,
                message=f"Label '{key}' is multiply defined.",
                explanation="Two or more \\label commands share the same name.",
                suggestion=f"Rename one of the '\\label{{{key}}}' definitions so every label is unique.",
                source="log",
            ))
            _update_file_stack(ln, file_stack)
            i += 1
            continue

        # 7. BibTeX / Biber warnings
        if re.search(r"Warning--I didn't find a database entry for", ln):
            m_bk = re.search(r'"([^"]+)"', ln)
            key = m_bk.group(1) if m_bk else "unknown"
            diags.append(Diagnostic(
                severity="warning",
                code="W_BIB_MISSING",
                file=cur_file,
                line=None,
                message=f"BibTeX entry '{key}' not found in .bib database.",
                explanation="BibTeX searched all .bib files listed in \\bibliography{...} and found no matching key.",
                suggestion=f"Add the verified BibTeX entry for '{key}' or fix the typo in \\cite{{{key}}}.",
                source="log",
            ))
            _update_file_stack(ln, file_stack)
            i += 1
            continue

        # 8. Overfull \hbox (low-noise info)
        m_oh = re.search(r"Overfull \\hbox \(([0-9.]+pt) too wide\).*lines (\d+)--(\d+)", ln)
        if m_oh:
            pts, l1, l2 = m_oh.group(1), int(m_oh.group(2)), m_oh.group(3)
            diags.append(Diagnostic(
                severity="info",
                code="I_OVERFULL_HBOX",
                file=cur_file,
                line=l1,
                message=f"Overfull \\hbox ({pts} too wide) at lines {l1}--{l2}.",
                explanation="Content extends slightly past the right margin.",
                suggestion="Adjust wording, resize wide tables/figures, or break long equations.",
                source="log",
            ))
            _update_file_stack(ln, file_stack)
            i += 1
            continue

        _update_file_stack(ln, file_stack)
        i += 1

    return diags
