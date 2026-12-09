"""Integration step: command-line entry point. Contract only; not implemented yet.

Usage (planned):
    python -m stuck_report INPUT.csv [--report-date YYYY-MM-DD] [--out REPORT.html]

Exit codes: 0 report written (including the "no applicants" page);
            2 input cannot be used (InputError) - message printed, no file written.
"""

from __future__ import annotations


def main(argv: list[str] | None = None) -> int:
    raise NotImplementedError
