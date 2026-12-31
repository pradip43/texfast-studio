"""texdiag v0.2.0 — Pure-Python LaTeX static checker, log explainer & rule-based quick-fix diffs."""
from .models import Diagnostic
from .static_checker import check_static, check_project_refs, run_chktex
from .log_explainer import explain_log
from .quickfix import QuickFix, propose_fixes, make_non_destructive, summarize_root_causes

__all__ = [
    "Diagnostic",
    "QuickFix",
    "check_static",
    "check_project_refs",
    "run_chktex",
    "explain_log",
    "propose_fixes",
    "make_non_destructive",
]
