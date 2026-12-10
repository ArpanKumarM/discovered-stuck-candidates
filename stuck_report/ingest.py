"""Read the CSV export (DoD §3.1).

Standard library only. Every problem that makes the file unusable is raised as
models.InputError with a plain-English message; nothing else escapes.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

from .models import (
    OPTIONAL_COLUMNS,
    REQUIRED_COLUMNS,
    IngestResult,
    InputError,
    Row,
    normalize_header,
)

_REQUIRED_BY_KEY = {normalize_header(h): (h, attr) for h, attr in REQUIRED_COLUMNS.items()}
_OPTIONAL_KEYS = {normalize_header(h) for h in OPTIONAL_COLUMNS}

# Physical line breaks: CRLF, LF or a lone CR. Other Unicode separators
# (e.g. U+2028) are ordinary characters inside a cell, not line breaks.
_LINE_RE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$")


def _allow_long_fields() -> None:
    """Lift Python csv's hidden per-field size limit (131,072 characters by
    default). Without this, a legitimately long cell (e.g. pasted notes) makes
    the csv module raise an error that looks like file damage. The whole file
    is already in memory, so the limit protects nothing here.

    csv.field_size_limit() is process-wide and takes a C long, whose size
    differs by platform (sys.maxsize can overflow it, e.g. on Windows), so we
    halve until the platform accepts the value."""
    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return
        except OverflowError:
            limit //= 2


def _unnamed(position: int) -> str:
    """Stable name for a column whose header cell is blank (1-based position)."""
    return f"(unnamed column {position})"


def read(path: Path) -> IngestResult:
    """Read the file's bytes and delegate to parse_bytes()."""
    try:
        data = Path(path).read_bytes()
    except FileNotFoundError:
        raise InputError(f"The file {Path(path).name} could not be found.") from None
    except IsADirectoryError:
        raise InputError(f"{Path(path).name} is a folder, not a CSV file.") from None
    except OSError as exc:
        raise InputError(
            f"The file {Path(path).name} could not be opened "
            f"({exc.strerror or 'unknown reason'})."
        ) from None
    return parse_bytes(data)


def _decode(data: bytes) -> str:
    if b"\x00" in data:
        raise InputError(
            "This file does not look like a CSV text file (it contains binary "
            "content). Please export the applicant list again as CSV and try again."
        )
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        line = data[: exc.start].count(b"\n") + 1
        raise InputError(
            f"This file is not saved as UTF-8 text (the first unreadable character "
            f"is on line {line}). Please export it again as \"CSV UTF-8\" and try again."
        ) from None


def _is_blank_line(raw: str) -> bool:
    """Only a genuinely blank line (nothing but whitespace) is skipped. A line
    of commas is a real CSV record with empty fields and is kept, so it shows
    up in Needs review instead of disappearing."""
    return raw.strip() == ""


def _quote_list(names: list[str]) -> str:
    quoted = [f'"{n}"' for n in names]
    if len(quoted) == 1:
        return quoted[0]
    return ", ".join(quoted[:-1]) + " and " + quoted[-1]


def parse_bytes(data: bytes) -> IngestResult:
    """Turn raw file bytes into rows.

    Must:
      * check explicitly for NUL bytes before parsing -> InputError (binary content);
      * decode UTF-8, removing a BOM if present; other encodings -> InputError;
      * treat 0-byte, whitespace-only and header-only input as empty
        (IngestResult(empty=True, rows=[])), not as an error;
      * match headers with models.normalize_header; a missing required column,
        or ANY header name appearing more than once -> InputError naming it;
        unknown headers -> ignored_columns; a blank header cell is named
        "(unnamed column N)" (1-based) and treated as an unknown column;
        no recognisable header row -> InputError;
      * parse with csv in strict mode; an unclosed quote or other structural
        parse error -> InputError with the line number; no partial result;
      * skip fully blank lines and count them;
      * a record with the wrong number of fields -> Row(readable=False, raw_text=...);
      * record Row.line as the physical line where the record starts.
    Raises only models.InputError.

    Only physical lines containing nothing but whitespace are blank. A record
    of empty fields such as ",,,,," is kept as a row (it goes to Needs review).
    """
    text = _decode(data)
    lines = _LINE_RE.findall(text)
    _allow_long_fields()
    reader = csv.reader(iter(lines), strict=True)

    # (start line, end line, cells) for every record, read in full first so a
    # parse error anywhere gives no partial result.
    records: list[tuple[int, int, list[str]]] = []
    while True:
        start = reader.line_num + 1
        try:
            cells = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            if "field larger than field limit" in str(exc):
                raise InputError(
                    f"The file could not be read: line {reader.line_num} contains "
                    f"a value that is too long to process. Please check that line "
                    f"in the export."
                ) from None
            if reader.line_num >= len(lines) and "end of data" in str(exc):
                raise InputError(
                    f"The file could not be read: a quote (\") opened on line {start} "
                    f"is never closed. Please check that line in the export."
                ) from None
            raise InputError(
                f"The file could not be read: line {reader.line_num} has a "
                f"misplaced quote (\") or other damage. Please check that line "
                f"in the export."
            ) from None
        except Exception:  # defensive: anything else the csv module raises
            raise InputError(
                f"The file could not be read near line {reader.line_num}. "
                f"Please check that line in the export."
            ) from None
        records.append((start, reader.line_num, cells))

    blank_lines = 0
    header: list[str] | None = None
    data_records: list[tuple[int, int, list[str]]] = []
    for rec in records:
        start, end, cells = rec
        if _is_blank_line("".join(lines[start - 1:end])):
            blank_lines += end - start + 1
            continue
        if header is None:
            header = cells
            header_line = start
        else:
            data_records.append(rec)

    if header is None:
        return IngestResult(rows=[], columns=[], ignored_columns=[],
                            blank_lines=blank_lines, empty=True)

    # --- match header cells -------------------------------------------------
    # Every column keeps its data: a blank header cell gets a stable name
    # "(unnamed column N)", and any name used twice stops the run, so no value
    # is ever silently overwritten or dropped.
    required_at: dict[str, int] = {}   # Row attribute -> column index
    duplicated: list[str] = []         # display names, in header order
    ignored: list[str] = []
    extra_at: list[tuple[str, int]] = []  # (extras name, column index)
    first_by_key: dict[str, str] = {}  # normalized name -> display name
    for i, cell in enumerate(header):
        key = normalize_header(cell)
        if key in _REQUIRED_BY_KEY:
            display = _REQUIRED_BY_KEY[key][0]
        elif key:
            display = cell.strip()
        else:
            cell = display = _unnamed(i + 1)
            key = normalize_header(cell)
        if key in first_by_key:
            first = first_by_key[key]
            if first not in duplicated:
                duplicated.append(first)
            continue
        first_by_key[key] = display
        if key in _REQUIRED_BY_KEY:
            required_at[_REQUIRED_BY_KEY[key][1]] = i
            continue
        if key not in _OPTIONAL_KEYS:
            ignored.append(cell)
        extra_at.append((cell, i))

    if not required_at:
        raise InputError(
            f"No header row was found. The first line with content (line "
            f"{header_line}) should contain the column names "
            f"{_quote_list(list(REQUIRED_COLUMNS))}."
        )
    if duplicated:
        raise InputError(
            f"The column {_quote_list(duplicated)} appears more than once in the "
            f"header row. Please remove the extra copy and try again."
            if len(duplicated) == 1 else
            f"The columns {_quote_list(duplicated)} each appear more than once in "
            f"the header row. Please remove the extra copies and try again."
        )
    missing = [h for h, attr in REQUIRED_COLUMNS.items() if attr not in required_at]
    if missing:
        raise InputError(
            f"The required column {_quote_list(missing)} is missing from the "
            f"header row. Please export the file again with that column included."
            if len(missing) == 1 else
            f"The required columns {_quote_list(missing)} are missing from the "
            f"header row. Please export the file again with those columns included."
        )

    # --- build rows ---------------------------------------------------------
    width = len(header)
    rows: list[Row] = []
    for start, end, cells in data_records:
        if len(cells) != width:
            raw = "".join(lines[start - 1:end]).rstrip("\r\n")
            rows.append(Row(line=start, readable=False, raw_text=raw))
            continue
        fields = {attr: cells[i] for attr, i in required_at.items()}
        extras = {name: cells[i] for name, i in extra_at}
        rows.append(Row(line=start, extras=extras, **fields))

    return IngestResult(
        rows=rows,
        columns=list(header),
        ignored_columns=ignored,
        blank_lines=blank_lines,
        empty=not rows,
    )
