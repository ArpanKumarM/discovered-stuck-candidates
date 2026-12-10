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
  * No existing file is ever overwritten, not even an earlier report. If the
    output path is taken, the report is saved next to it under the first free
    numbered name ("name (2).html", "name (3).html", ...) and the summary says so.
  * The report is written in full to a temporary file first and then published
    with an operation that itself refuses to replace an existing file (a hard
    link, or exclusive creation where hard links are not supported), so a file
    that appears while the export is being processed is still never replaced.
    A half-written report never exists and no temporary file is left behind.
  * If a run fails, nothing is written and an earlier report at the output
    path is left exactly as it was. The message says plainly that no new report
    was made and which report date the existing file is for.
  * The output must be an .html/.htm file and never the input file. The export
    must be a regular file (not a folder or a pipe).
  * Filesystem problems (permissions, symlink loops, ...) give a plain message
    and exit code 2, never a traceback.
"""

from __future__ import annotations

import argparse
import os
import re
import stat
import sys
import tempfile
from datetime import date
from pathlib import Path

from . import ingest, report, resolve, rules
from .models import InputError

EXIT_OK, EXIT_BUG, EXIT_INPUT = 0, 1, 2
DEFAULT_DIR = Path("reports")
MAX_COPIES = 999          # highest "(n)" tried before giving up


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
    """Work out and check the wanted output path. Raises UsageError; touches
    nothing. The path may already be taken: publish() then picks a free name."""
    name = f"stuck-candidates-{report_date.isoformat()}.html"
    try:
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
        same = target.resolve() == export.resolve()
    except (OSError, RuntimeError) as exc:   # e.g. a symlink loop (3.12: RuntimeError)
        raise UsageError(
            f"'{out or DEFAULT_DIR}' cannot be used as the report location ({_reason(exc)}). "
            f"Choose a different --out location.") from None
    if same:
        raise UsageError("The report cannot be saved over the export file itself.")
    return target


def check_export(export: Path) -> None:
    """Stop before reading if the export is not a regular file: a folder fails
    oddly and a named pipe would block forever. A missing file is left to
    ingest, which already explains it."""
    try:
        st = os.stat(export)
    except FileNotFoundError:
        return
    except (OSError, RuntimeError) as exc:
        raise UsageError(f"The export {export} could not be opened ({_reason(exc)}).") from None
    if stat.S_ISDIR(st.st_mode):
        raise UsageError(f"{export} is a folder, not a CSV file. Give the CSV file exported "
                         f"from Discovered.")
    if not stat.S_ISREG(st.st_mode):
        raise UsageError(f"{export} is not a regular file (it may be a pipe or a device). "
                         f"Give the CSV file exported from Discovered.")


def _reason(exc: BaseException) -> str:
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror
    text = str(exc)
    if "loop" in text.lower():
        return "it is a symbolic link that points back to itself"
    return text or type(exc).__name__


class NoFreeName(Exception):
    """Every numbered name up to MAX_COPIES is taken."""


def _candidates(target: Path):
    yield target
    for n in range(2, MAX_COPIES + 1):
        yield target.with_name(f"{target.stem} ({n}){target.suffix}")


class UnsafeLocation(Exception):
    """The folder can't publish a file atomically without replacing others."""


def _remove_temp(tmp: str) -> str | None:
    """Remove our temporary file. Returns a warning if that fails (it never
    turns a saved report into a failure, nor hides a real error)."""
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    except OSError as exc:
        return (f"a temporary file could not be removed: {tmp} ({_reason(exc)}). "
                f"It is not a report; you can delete it.")
    return None


def publish(target: Path, text: str) -> tuple[Path, str | None]:
    """Save text at target, or at the first free numbered name next to it.

    The full report is first written to a temporary file in the same folder,
    then published with os.link, which atomically fails if the name is taken.
    There is deliberately no fallback: if the folder doesn't support hard
    links, the run fails and nothing is published, rather than risk a partial
    report or another file being replaced or removed.

    Returns (path written, cleanup warning or None)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".stuck-report-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        for cand in _candidates(target):
            try:
                os.link(tmp, cand)          # atomic; FileExistsError if taken
            except FileExistsError:
                continue
            except OSError as exc:          # no hard links here (EPERM, ENOTSUP, EXDEV, ...)
                raise UnsafeLocation(
                    f"the folder {target.parent} can't save the report safely "
                    f"({_reason(exc)}), so nothing was saved there. Choose an --out "
                    f"location on this computer's own disk.") from exc
            break
        else:
            raise NoFreeName(
                f"'{target}' and the numbered names up to ({MAX_COPIES}) next to it all "
                f"already exist. Move some old reports or choose a different --out location.")
    except BaseException:
        warning = _remove_temp(tmp)
        if warning:
            print(f"Warning: {warning}", file=sys.stderr)
        raise
    return cand, _remove_temp(tmp)


def _failure_note(target: Path) -> str:
    """Tell the user no new report exists and what happened to any earlier one.
    The earlier report is never changed or removed."""
    note = "No new report was generated."
    try:
        ours = target.is_file() and _is_our_report(target)
        if ours:
            with target.open("rb") as f:
                head = f.read(4096)
    except (OSError, RuntimeError):   # vanished or unreadable meanwhile: say nothing about it
        ours = False
    if ours:
        m = re.search(rb"<title>Stuck candidates report (\d{4}-\d{2}-\d{2})</title>", head)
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
        check_export(args.export)
    except UsageError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_INPUT

    try:
        ing = ingest.read(args.export)
        resolved = resolve.resolve(ing.rows, report_date)
        summary = rules.summarize(ing, resolved, report_date, args.export.name)
        html = report.render(summary)
    except InputError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print(_failure_note(target), file=sys.stderr)
        return EXIT_INPUT
    except Exception as exc:  # a bug: say so plainly, never leave a stale report
        print(f"Unexpected error ({type(exc).__name__}: {exc}). This is a problem "
              f"in the tool, not in your file.", file=sys.stderr)
        print(_failure_note(target), file=sys.stderr)
        return EXIT_BUG

    try:
        written, cleanup_warning = publish(target, html)
    except (NoFreeName, UnsafeLocation) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print(_failure_note(target), file=sys.stderr)
        return EXIT_INPUT
    except (OSError, RuntimeError) as exc:
        print(f"Error: the report could not be saved to {target} ({_reason(exc)}).",
              file=sys.stderr)
        print(_failure_note(target), file=sys.stderr)
        return EXIT_INPUT
    except Exception as exc:
        print(f"Unexpected error while saving ({type(exc).__name__}: {exc}). This is a "
              f"problem in the tool, not in your file.", file=sys.stderr)
        print(_failure_note(target), file=sys.stderr)
        return EXIT_BUG

    lines = _summary_lines(summary, written)
    if written != target:
        lines.insert(0, f"{target} already exists, so this report was saved as {written} "
                        f"instead. The existing file was not changed.")
    print("\n".join(lines))
    if cleanup_warning:   # the report itself was saved: still a success
        print(f"Warning: the report was saved, but {cleanup_warning}", file=sys.stderr)
    return EXIT_OK
