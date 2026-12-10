"""Shared data contract for every module (see DEFINITION_OF_DONE.md).

Pipeline, each step a pure function except at the ends:

    ingest.read(path) / ingest.parse_bytes(data)   -> IngestResult   (raises InputError)
    resolve.resolve(rows, report_date)             -> ResolveResult
    rules.decide(application, report_date)         -> Decision
    rules.summarize(ingest, resolved, report_date, source_name) -> Summary
    report.render(summary)                         -> str (HTML)
    cli.main(argv)                                 -> exit code (only module touching the filesystem besides ingest.read)

Rules every module follows:
  * Raw cell text is kept unchanged on Row; normalization happens only in the
    helper functions below, so every module normalizes the same way.
  * Nothing is filled in or guessed. A blank stays "".
  * Every input row ends up either in Application.rows or in
    ResolveResult.duplicates (exactly once). Accounting.check() enforces this.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from .dates import ParsedDate

# ---------------------------------------------------------------------------
# Columns
# ---------------------------------------------------------------------------

#: Header text as the customer exports it -> Row attribute name.
REQUIRED_COLUMNS: dict[str, str] = {
    "Candidate Name": "name",
    "Email": "email",
    "Job Title": "job_title",
    "Hiring Manager": "manager",
    "Status": "status",
    "Status Date": "status_date",
}

#: Known but optional columns: carried in Row.extras, never affect outcomes,
#: and (unlike unknown columns) are not reported as "ignored".
OPTIONAL_COLUMNS: tuple[str, ...] = ("Assessment Score",)


def normalize_header(text: str) -> str:
    """Header matching key: trim, collapse inner whitespace, ignore case.
    Also strips a stray BOM in case a caller did not decode with utf-8-sig."""
    return " ".join(text.replace("﻿", "").split()).casefold()


# ---------------------------------------------------------------------------
# Statuses
# ---------------------------------------------------------------------------

class Status(str, Enum):
    """The 7 statuses seen in the export. Values are the customer's spelling."""
    NEW_CANDIDATE = "New candidate"
    SEND_ASSESSMENT = "Send Assessment"
    ASSESSMENT_COMPLETED = "Assessment Completed"
    INTERVIEW_REQUESTED = "Interview Requested"
    INTERVIEW_SCHEDULED = "Interview Scheduled"
    OFFER_SENT = "Offer Sent"
    REJECTED = "Rejected"


_STATUS_LOOKUP = {" ".join(s.value.split()).casefold(): s for s in Status}


def match_status(raw: str) -> Status | None:
    """Map a raw Status cell to a known Status, ignoring case and extra spaces.
    Returns None for blank or unknown values (the caller decides which)."""
    return _STATUS_LOOKUP.get(" ".join(raw.split()).casefold())


# ---------------------------------------------------------------------------
# Normalization helpers (identity and comparison, DoD §3.2)
# ---------------------------------------------------------------------------

def normalize_text(raw: str) -> str:
    """Trim, collapse inner whitespace, ignore case. Used for identity and for
    comparing Candidate Name / Hiring Manager / Status between rows."""
    return " ".join(raw.split()).casefold()


def normalize_email(raw: str) -> str:
    """Trim and lowercase only. Inner characters (including spaces) are kept,
    so a malformed address is never silently turned into a different one."""
    return raw.strip().lower()


AppKey = tuple[str, str]  # (normalize_email(email), normalize_text(job title))


def application_key(email: str, job_title: str) -> AppKey | None:
    """Identity of an application, or None when Email or Job Title is blank.
    Rows with a None key are never merged, deduplicated or put in conflict."""
    e, j = normalize_email(email), normalize_text(job_title)
    return (e, j) if e and j else None


# ---------------------------------------------------------------------------
# Ingest output
# ---------------------------------------------------------------------------

class InputError(Exception):
    """The file cannot be used at all. The message is shown to the office
    manager as-is, so it must be plain English and name the column or line."""


@dataclass(frozen=True)
class Row:
    """One data record from the CSV.

    `line` is the physical line where the record starts (header = line 1), so
    a quoted field containing line breaks does not shift later line numbers.
    For an unreadable row (wrong field count) `readable` is False, all six
    fields are "", and `raw_text` holds the original text for display.
    """
    line: int
    name: str = ""
    email: str = ""
    job_title: str = ""
    manager: str = ""
    status: str = ""
    status_date: str = ""
    extras: dict[str, str] = field(default_factory=dict, compare=False)
    readable: bool = True
    raw_text: str = ""

    @property
    def key(self) -> AppKey | None:
        if not self.readable:
            return None
        return application_key(self.email, self.job_title)


@dataclass
class IngestResult:
    rows: list[Row]                    # every data record, in file order, readable or not
    columns: list[str]                 # header cells as they appear in the file
    ignored_columns: list[str]         # unknown headers (not required, not optional)
    blank_lines: int = 0               # fully blank lines skipped
    empty: bool = False                # 0-byte, whitespace-only or header-only file


# ---------------------------------------------------------------------------
# Resolve output
# ---------------------------------------------------------------------------

@dataclass
class Application:
    """All kept rows sharing one identity. A row without identity, or an
    unreadable row, is an Application of its own with key None."""
    key: AppKey | None
    rows: list[Row]                    # >= 1, file order, duplicates already removed
    conflict: bool = False             # True when rows disagree (DoD §3.2)

    @property
    def lines(self) -> tuple[int, ...]:
        return tuple(r.line for r in self.rows)

    @property
    def row(self) -> Row:
        """The representative row. Only meaningful when not in conflict."""
        return self.rows[0]


@dataclass(frozen=True)
class DuplicateRemoved:
    line: int                                   # the removed row
    kept_line: int                              # the row it duplicates
    differing: dict[str, tuple[str, str]] = field(default_factory=dict, compare=False)
    # ignored fields whose values differed: column -> (kept value, removed value)


class NoticeKind(str, Enum):
    NAME_MISSING = "name_missing"                     # shown in manager message and page
    DUPLICATE_REMOVED = "duplicate_removed"           # page summary
    IGNORED_FIELDS_DIFFER = "ignored_fields_differ"   # page summary
    UNKNOWN_COLUMNS = "unknown_columns"               # page summary
    BLANK_LINES = "blank_lines"                       # page summary


#: Notices that may appear inside a hiring manager's message (DoD §3.5, §3.6).
MANAGER_VISIBLE_NOTICES = frozenset({NoticeKind.NAME_MISSING})


@dataclass(frozen=True)
class Notice:
    """A warning. Never changes an outcome."""
    kind: NoticeKind
    message: str                       # plain English, unescaped (report escapes)
    lines: tuple[int, ...] = ()


@dataclass
class ResolveResult:
    applications: list[Application]    # file order of each application's first row
    duplicates: list[DuplicateRemoved]
    notices: list[Notice] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Rules output
# ---------------------------------------------------------------------------

class Outcome(str, Enum):
    """Exactly one per application (DoD §3.3)."""
    STUCK = "stuck"
    ON_TRACK = "on_track"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"


class Reason(str, Enum):
    """Why an application needs review. An application lists every reason
    that applies, in this order, which is also the precedence order."""
    UNREADABLE_ROW = "unreadable_row"
    MISSING_EMAIL = "missing_email"
    MISSING_JOB_TITLE = "missing_job_title"
    CONFLICT = "conflict"
    MISSING_STATUS = "missing_status"
    UNKNOWN_STATUS = "unknown_status"
    MISSING_MANAGER = "missing_manager"
    MISSING_DATE = "missing_date"
    INVALID_DATE = "invalid_date"


@dataclass
class Decision:
    application: Application
    outcome: Outcome
    reasons: tuple[Reason, ...] = ()        # non-empty iff outcome is NEEDS_REVIEW
    status: Status | None = None            # matched status, if any
    parsed_date: ParsedDate | None = None   # None for conflicts / unreadable rows
    days_in_status: int | None = None       # when the date is valid (also on review items)
    limit: int | None = None                # stuck limit for the status, if any
    is_over_limit: bool | None = None       # None when it cannot be evaluated
    next_action: str | None = None          # set when outcome is STUCK
    manager: str = ""                       # display spelling ("" if missing)
    notices: list[Notice] = field(default_factory=list)
    group: int | None = None                # index into Summary.candidate_groups, if any


@dataclass(frozen=True)
class CandidateGroup:
    """One candidate (by email) who applied for two or more *different, known*
    job titles. Stored once on the Summary, so the size of the shared
    information grows linearly with the number of applications; each Decision
    refers to its group by index (Decision.group). Office-manager page only."""
    email: str                         # normalized email
    name: str                          # first non-blank candidate name ("" if none)
    decision_indexes: tuple[int, ...]  # into Summary.decisions, file order, known job titles only
    unknown_job_records: int = 0       # same email, blank job title (not counted as jobs)


@dataclass
class Accounting:
    """Row and application counts. check() enforces the DoD invariants."""
    input_rows: int
    duplicates_removed: int
    rows_in_applications: int
    applications: int
    stuck: int
    on_track: int
    rejected: int
    needs_review: int

    def check(self) -> None:
        """Raise AssertionError (a bug, never bad input) if counts don't add up."""
        assert self.input_rows == self.duplicates_removed + self.rows_in_applications, (
            f"rows: {self.input_rows} != {self.duplicates_removed} duplicates "
            f"+ {self.rows_in_applications} in applications")
        assert self.applications == (
            self.stuck + self.on_track + self.rejected + self.needs_review), (
            f"applications: {self.applications} != stuck {self.stuck} + on track "
            f"{self.on_track} + rejected {self.rejected} + review {self.needs_review}")


@dataclass
class Summary:
    """Everything report.render() needs. Built by rules.summarize()."""
    source_name: str                   # input file name, shown on the page
    report_date: date
    decisions: list[Decision]
    accounting: Accounting
    duplicates: list[DuplicateRemoved]
    ignored_columns: list[str]
    blank_lines: int
    notices: list[Notice]              # file-level notices (page summary only)
    empty: bool = False
    candidate_groups: list[CandidateGroup] = field(default_factory=list)

    def stuck_by_manager(self) -> dict[str, list[Decision]]:
        """Stuck decisions grouped by normalized manager name, keyed by the first
        display spelling seen; each list sorted by days in status, longest first."""
        groups: dict[str, list[Decision]] = {}
        display: dict[str, str] = {}
        for d in self.decisions:
            if d.outcome is Outcome.STUCK:
                k = normalize_text(d.manager)
                display.setdefault(k, d.manager)
                groups.setdefault(k, []).append(d)
        return {
            display[k]: sorted(v, key=lambda d: (-(d.days_in_status or 0), d.application.lines))
            for k, v in sorted(groups.items())
        }

    def needs_review(self) -> list[Decision]:
        """Review items: conflicts first, then the rest, each in file order."""
        items = [d for d in self.decisions if d.outcome is Outcome.NEEDS_REVIEW]
        return sorted(items, key=lambda d: (Reason.CONFLICT not in d.reasons, d.application.lines))
