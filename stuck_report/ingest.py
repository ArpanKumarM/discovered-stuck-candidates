"""Track A: read the CSV export (DoD §3.1). Contract only; not implemented yet."""

from __future__ import annotations

from pathlib import Path

from .models import IngestResult


def read(path: Path) -> IngestResult:
    """Read the file's bytes and delegate to parse_bytes()."""
    raise NotImplementedError


def parse_bytes(data: bytes) -> IngestResult:
    """Turn raw file bytes into rows.

    Must:
      * check explicitly for NUL bytes before parsing -> InputError (binary content);
      * decode UTF-8, removing a BOM if present; other encodings -> InputError;
      * treat 0-byte, whitespace-only and header-only input as empty
        (IngestResult(empty=True, rows=[])), not as an error;
      * match headers with models.normalize_header; a missing or duplicated
        required column -> InputError naming it; unknown headers -> ignored_columns;
        no recognisable header row -> InputError;
      * parse with csv in strict mode; an unclosed quote or other structural
        parse error -> InputError with the line number; no partial result;
      * skip fully blank lines and count them;
      * a record with the wrong number of fields -> Row(readable=False, raw_text=...);
      * record Row.line as the physical line where the record starts.
    Raises only models.InputError.
    """
    raise NotImplementedError
