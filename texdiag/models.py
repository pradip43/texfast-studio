"""Data models for texdiag (pure Python stdlib, zero AI)."""
from dataclasses import dataclass, asdict
from typing import Optional


@dataclass(frozen=True)
class Diagnostic:
    severity: str  # "error" | "warning" | "info"
    code: str      # stable rule ID, e.g. "E_UNMATCHED_ENV"
    file: str
    line: Optional[int]
    message: str
    explanation: str
    suggestion: str
    source: str    # "static" | "log" | "chktex"

    def to_dict(self) -> dict:
        return asdict(self)
