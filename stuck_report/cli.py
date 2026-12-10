"""Command-line entry point.

    python -m stuck_report EXPORT.csv [--date YYYY-MM-DD] [--out REPORT.html]

  --date  report date that days in status are counted to (default: today)
  --out   where to write the report: an .html file, or a folder
          (default: reports/stuck-candidates-<date>.html)

Exit codes:
  0  report written (including the "no applicants" page)
  1  unexpected internal error (a bug); no report written
  2  the export or the options cannot be used; message printed, no report written

Safety:
  * The report is written to a temporary file and moved into place only when
    complete, so a half-written report never exists.
  * If a run fails, nothing is written and an earlier report at the output
    path is left exactly as it was. The message says plainly that no new report
    was made and which report date the existing file is for.
  * The output must be an .html/.htm file and never the input file. An existing
    file at the output path is only replaced if it is one of our own reports;
    anything else is left untouched and the run stops.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

from . import ingest, report, resolve, rules
from .models import InputError

EXIT_OK, EXIT_BUG, EXIT_INPUT = 0, 1, 2
DEFAULT_DIR = Path("reports")


class UsageError(Exception):
    """A problem with the command-line options (not with the export)."""


def _parse_report_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{text}' is not a date. Use the form YYYY-MM-DD, for example 2026-12-01.")


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m stuck_report",
        description="Make the weekly stuck-candidates report from a Discovered CSV export.")
    p.add_argument("export", type=Path, help="the CSV file exported from Discovered")
    p.add_argument("--date", type=_parse_report_date, default=None, metavar="YYYY-MM-DD",
                   help="report date to count days in status to (default: today)")
    p.add_argument("--out", type=Path, default=None, metavar="PATH",
                   help="report file (.html) or folder to write it in "
                        "(default: reports/stuck-candidates-<date>.html)")
    return p


def _is_our_report(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            head = f.read(4096)
    except OSError:
        return False
    return report.REPORT_MARKER.encode() in head


def output_path(export: Path, out: Path | None, report_date: date) -> Path:
    """Work out and check the output path. Raises UsageError; touches nothing."""
    name = f"stuck-candidates-{report_date.isoformat()}.html"
    if out is None:
        target = DEFAULT_DIR / name
    elif out.is_dir():
        target = out / name
    else:
        target = out
    if target.suffix.lower() not in (".html", ".htm"):
        raise UsageError(
            f"The report must be saved as an .html file, not '{target.name}'. "
            f"Choose a name ending in .html.")
    if target.resolve() == export.resolve():
        raise UsageError("The report cannot be saved over the export file itself.")
    if target.exists() and not target.is_file():
        raise UsageError(f"'{target}' exists and is not a file.")
    if target.exists() and not _is_our_report(target):
        raise UsageError(
            f"'{target}' already exists and was not made by this tool, so it was "
            f"left untouched. Choose a different --out location.")
    return target


def _write_atomically(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".stuck-report-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _failure_note(target: Path) -> str:
    """Tell the user no new report exists and what happened to any earlier one.
    The earlier report is never changed or removed."""
    note = "No new report was generated."
    if target.is_file() and _is_our_report(target):
        with target.open("rb") as f:
            m = re.search(rb"<title>Stuck candidates report (\d{4}-\d{2}-\d{2})</title>", f.read(4096))
        when = f" (report date {m[1].decode()})" if m else ""
        note += (f" The existing report at {target}{when} is unchanged and does "
                 f"not include this export.")
    return note


def _summary_lines(s, target: Path) -> list[str]:
    a = s.accounting
    if s.empty:
        return [f"Report written: {target}", "This export contains no applicants."]
    by_manager = ", ".join(f"{m} {len(ds)}" for m, ds in s.stuck_by_manager().items())
    return [
        f"Report written: {target}",
        f"Report date: {s.report_date.isoformat()}",
        f"{a.input_rows} rows read: {a.duplicates_removed} duplicate(s) removed, "
        f"{a.applications} applications.",
        f"Stuck: {a.stuck}" + (f" ({by_manager})" if by_manager else ""),
        f"Needs review: {a.needs_review}   On track: {a.on_track}   Rejected: {a.rejected}",
    ]


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)   # bad options exit 2 via argparse
    report_date = args.date or date.today()

    try:
        target = output_path(args.export, args.out, report_date)
    except UsageError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_INPUT

    try:
        ing = ingest.read(args.export)
        resolved = resolve.resolve(ing.rows, report_date)
        summary = rules.summarize(ing, resolved, report_date, args.export.name)
        html = report.render(summary)
        _write_atomically(target, html)
    except InputError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print(_failure_note(target), file=sys.stderr)
        return EXIT_INPUT
    except OSError as exc:
        print(f"Error: the report could not be saved to {target} ({exc.strerror or exc}).",
              file=sys.stderr)
        print(_failure_note(target), file=sys.stderr)
        return EXIT_INPUT
    except Exception as exc:  # a bug: say so plainly, never leave a stale report
        print(f"Unexpected error ({type(exc).__name__}: {exc}). This is a problem "
              f"in the tool, not in your file.", file=sys.stderr)
        print(_failure_note(target), file=sys.stderr)
        return EXIT_BUG

    print("\n".join(_summary_lines(summary, target)))
    return EXIT_OK
