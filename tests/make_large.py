"""Generate a large messy export with expected counts known by construction (AC19).

Every application is planned FIRST (its intended outcome and review reasons
are decided up front), then rows are emitted that should produce that
outcome. Expected counts are tallied from the plan, never from the tool.

This module deliberately imports nothing from stuck_report: the business
constants it needs are hard-coded below from DEFINITION_OF_DONE.md, so a bug
in the tool cannot leak into the expected numbers.

Usage:
    python tests/make_large.py OUT.csv [N_ROWS] [SEED]
writes the CSV and prints the expected counts as JSON.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

# ---------------------------------------------------------------------------
# Business constants, copied by hand from DEFINITION_OF_DONE.md §3
# ---------------------------------------------------------------------------

#: Stuck when days in status is strictly greater than the limit (§3.4).
LIMITS = {
    "Assessment Completed": 2,
    "Interview Requested": 3,
    "New candidate": 7,
    "Send Assessment": 7,
    "Interview Scheduled": 7,
    "Offer Sent": 7,
}
REJECTED = "Rejected"
OPEN_STATUSES = list(LIMITS)                 # the 6 known non-Rejected statuses
UNKNOWN_STATUSES = ["Hired", "On Hold", "Withdrawn", "Interviewing", "Pending"]

# Column order is deliberately not the customer's usual order (§3.1), and
# "Source" is an unknown column whose values vary.
HEADER = ["Email", "Candidate Name", "Status", "Job Title", "Status Date",
          "Hiring Manager", "Assessment Score", "Source"]
FIELDS = ["email", "name", "status", "job", "date", "manager", "score", "source"]

MANAGERS = ["Dana Wu", "Mike Torres", "Priya Shah", "Sam Okafor",
            "Lena Fischer", "Raj Patel"]
JOBS = ["Plumber", "Electrician", "HVAC Technician", "Office Assistant",
        "Dispatcher", "Apprentice Plumber", "Customer Service Rep",
        "Warehouse Associate"]
FIRST = ["Ana", "Ben", "Carla", "Dev", "Eli", "Fay", "Gus", "Hana", "Ivan",
         "Jo", "Kai", "Lena", "Max", "Nia", "Omar", "Pia", "Quinn", "Rosa",
         "Sol", "Tara", "Uma", "Vic", "Wes", "Xia", "Yan", "Zoe"]
LAST = ["Lopez", "Lee", "Nguyen", "Kim", "Santos", "Reyes", "Patel", "Smith",
        "Garcia", "O'Brien", "Chen", "Novak", "Okafor", "Silva", "Brown"]
SOURCES = ["Indeed", "Referral", "Website", "Craigslist", "Facebook", "Walk-in", ""]

# Strings that must never parse as a date (§3.1, AC16). Future dates are
# added separately, relative to the report date.
BAD_DATES = ["13/45/2026", "2026-02-30", "31/31/2026", "99/99/2026",
             "2026-13-01", "31 Feb 2026", "Nov 12 2026", "2026/11/12",
             "12-11-2026", "yesterday"]

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]       # locale-independent

STUCK, ON_TRACK, REJ, REVIEW = "stuck", "on_track", "rejected", "needs_review"


@dataclass
class Expected:
    input_rows: int = 0
    duplicates_removed: int = 0
    rows_in_applications: int = 0
    applications: int = 0
    stuck: int = 0
    on_track: int = 0
    rejected: int = 0
    needs_review: int = 0
    stuck_by_manager: dict[str, int] = field(default_factory=dict)
    review_reason_counts: dict[str, int] = field(default_factory=dict)
    conflicts: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class App:
    """One planned application: its rows (first row first) and its outcome."""
    rows: list[dict]
    outcome: str
    reasons: tuple[str, ...] = ()
    manager: str = ""          # canonical manager, used when outcome is stuck
    duplicates: int = 0        # how many of `rows` are duplicates to be removed


class _Gen:
    def __init__(self, rng: random.Random, report_date: date):
        self.rng = rng
        self.today = report_date
        self.next_id = 0

    # -- small helpers ------------------------------------------------------
    def fmt(self, d: date, style: str | None = None) -> str:
        style = style or self.rng.choice(["iso", "text", "us"])
        if style == "iso":
            return d.isoformat()
        if style == "text":
            return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
        return f"{d.month:02d}/{d.day:02d}/{d.year}"

    def ago(self, days: int, style: str | None = None) -> str:
        return self.fmt(self.today - timedelta(days=days), style)

    def bad_date(self) -> str:
        if self.rng.random() < 0.3:   # a real-looking date after the report date
            return self.fmt(self.today + timedelta(days=self.rng.randint(1, 30)))
        return self.rng.choice(BAD_DATES)

    def email(self) -> str:
        self.next_id += 1
        return f"cand{self.next_id:05d}@example.com"

    def name(self) -> str:
        n = f"{self.rng.choice(FIRST)} {self.rng.choice(LAST)}"
        return n if self.rng.random() > 0.02 else f"{n.split()[1]}, {n.split()[0]}"  # comma inside

    def manager_spelling(self, canonical: str) -> str:
        """Usually the canonical spelling; sometimes a case/space variant."""
        if self.rng.random() > 0.1:
            return canonical
        return self.rng.choice([f" {canonical.lower()} ", canonical.upper(),
                                canonical.replace(" ", "  "), canonical.lower()])

    def status_spelling(self, status: str) -> str:
        if self.rng.random() > 0.05:
            return status
        return self.rng.choice([status.lower(), status.upper(), f" {status} "])

    def extras(self) -> dict:
        score = "" if self.rng.random() < 0.15 else str(self.rng.randint(0, 100))
        return {"score": score, "source": self.rng.choice(SOURCES)}

    def row(self, *, name=None, email=None, job=None, manager="", status="", date_="") -> dict:
        return {"name": self.name() if name is None else name,
                "email": self.email() if email is None else email,
                "job": self.rng.choice(JOBS) if job is None else job,
                "manager": manager, "status": status, "date": date_, **self.extras()}

    # -- clean applications -------------------------------------------------
    def clean(self, outcome: str | None = None, **kw) -> App:
        """A clean application (known status, manager, valid date) whose
        outcome is chosen first: stuck, on_track or rejected."""
        outcome = outcome or self.rng.choices([STUCK, ON_TRACK, REJ], [5, 4, 1])[0]
        mgr = self.rng.choice(MANAGERS)
        if outcome == REJ:
            status, days = REJECTED, self.rng.randint(0, 60)
        else:
            status = self.rng.choice(OPEN_STATUSES)
            limit = LIMITS[status]
            days = (self.rng.randint(limit + 1, limit + 40) if outcome == STUCK
                    else self.rng.randint(0, limit))
        r = self.row(manager=self.manager_spelling(mgr), status=self.status_spelling(status),
                     date_=self.ago(days), **kw)
        return App([r], outcome, manager=mgr if outcome == STUCK else "")

    # -- duplicates ---------------------------------------------------------
    def equivalent_copy(self, r: dict, valid_date: bool) -> dict:
        """A row that must count as a duplicate of r (§3.2): only ignored
        fields, date format, or case/spacing of compared fields change."""
        c = dict(r)
        kinds = ["score", "source", "email_case", "job_case"]
        if valid_date:
            kinds.append("date_format")
        if r["name"]:
            kinds.append("name_case")
        if r["manager"]:
            kinds.append("manager_case")
        if r["status"]:
            kinds.append("status_case")
        kind = self.rng.choice(kinds)
        if kind == "score":
            c["score"] = str((int(r["score"] or 0) + self.rng.randint(1, 30)) % 101)
        elif kind == "source":
            c["source"] = self.rng.choice([s for s in SOURCES if s != r["source"]])
        elif kind == "email_case":
            c["email"] = f" {r['email'].upper()} "
        elif kind == "job_case":
            c["job"] = f"  {r['job'].lower()}"
        elif kind == "date_format":
            d = _parse_own(r["date"])
            c["date"] = self.fmt(d, self.rng.choice([s for s in ("iso", "text", "us")
                                                     if self.fmt(d, s) != r["date"]]))
        elif kind == "name_case":
            c["name"] = r["name"].upper().replace(" ", "  ")
        elif kind == "manager_case":
            c["manager"] = f" {r['manager'].strip().lower()} "
        else:
            c["status"] = r["status"].strip().lower()
        return c

    def with_duplicates(self, app: App, exact: bool, copies: int = 1) -> App:
        first = app.rows[0]
        valid = _parse_own(first["date"]) is not None
        for _ in range(copies):
            app.rows.append(dict(first) if exact else self.equivalent_copy(first, valid))
        app.duplicates += copies
        return app

    # -- conflicts ----------------------------------------------------------
    def conflict(self) -> App:
        """Same email + job, a compared field differs. All rows are otherwise
        clean so the only reason is CONFLICT."""
        mgr = self.rng.choice(MANAGERS)
        status = self.rng.choice(OPEN_STATUSES)
        days = self.rng.randint(0, 40)
        a = self.row(manager=mgr, status=status, date_=self.ago(days))
        b = dict(a, **self.extras())
        kind = self.rng.choice(["date", "status", "manager", "name"])
        if kind == "date":
            b["date"] = self.ago(days + self.rng.randint(1, 10))
        elif kind == "status":
            b["status"] = self.rng.choice([s for s in OPEN_STATUSES + [REJECTED] if s != status])
        elif kind == "manager":
            b["manager"] = self.rng.choice([m for m in MANAGERS if m != mgr])
        else:
            b["name"] = a["name"] + "-Smith"
        return App([a, b], REVIEW, ("CONFLICT",))

    # -- review items -------------------------------------------------------
    def no_identity(self, blank_email: bool, blank_job: bool) -> App:
        """Blank Email and/or Job Title; every other field clean."""
        status = self.rng.choice(OPEN_STATUSES)
        r = self.row(email="" if blank_email else None, job="" if blank_job else None,
                     manager=self.rng.choice(MANAGERS), status=status,
                     date_=self.ago(self.rng.randint(0, 30)))
        reasons = (("MISSING_EMAIL",) if blank_email else ()) + \
                  (("MISSING_JOB_TITLE",) if blank_job else ())
        return App([r], REVIEW, reasons)

    def field_problems(self, status_kind: str, mgr_blank: bool, date_kind: str) -> App:
        """status_kind: ok / missing / unknown / rejected;
        date_kind: ok / blank / invalid. Outcome follows §3.3 precedence."""
        if status_kind == "ok":
            status = self.rng.choice(OPEN_STATUSES)
        elif status_kind == "missing":
            status = ""
        elif status_kind == "unknown":
            status = self.rng.choice(UNKNOWN_STATUSES)
        else:
            status = REJECTED
        date_ = {"ok": lambda: self.ago(self.rng.randint(0, 30)),
                 "blank": lambda: "",
                 "invalid": self.bad_date}[date_kind]()
        mgr = "" if mgr_blank else self.rng.choice(MANAGERS)
        r = self.row(manager=mgr, status=status, date_=date_)
        later = ((("MISSING_MANAGER",) if mgr_blank else ())
                 + {"ok": (), "blank": ("MISSING_DATE",), "invalid": ("INVALID_DATE",)}[date_kind])
        if status_kind == "rejected":                         # step 4 wins over step 5
            return App([r], REJ)
        if status_kind in ("missing", "unknown"):             # step 3, plus step-5 reasons
            first = "MISSING_STATUS" if status_kind == "missing" else "UNKNOWN_STATUS"
            return App([r], REVIEW, (first,) + later)
        assert later, "an 'ok' status needs at least one step-5 problem"
        return App([r], REVIEW, later)


def _parse_own(text: str) -> date | None:
    """Parse only the three shapes this generator itself writes (to re-format
    a valid date for an equivalent duplicate). Returns None for anything else."""
    try:
        if "-" in text:
            y, m, d = text.split("-")
            return date(int(y), int(m), int(d))
        if "/" in text:
            m, d, y = text.split("/")
            return date(int(y), int(m), int(d))
        d, mon, y = text.split(" ")
        return date(int(y), MONTHS.index(mon) + 1, int(d))
    except ValueError:
        return None


def _plan(g: _Gen, n_rows: int) -> list[App]:
    rng = g.rng
    pinned: list[App] = []
    apps: list[App] = []

    # Pinned head: one stuck application per manager with the canonical
    # spelling, so the canonical spelling is the first one seen (§3.5 display).
    for m in MANAGERS:
        r = g.row(manager=m, status="Offer Sent", date_=g.ago(20, "iso"))
        pinned.append(App([r], STUCK, manager=m))

    # Boundaries (AC9): each limit is on track, limit + 1 is stuck, in every format.
    for status, limit in LIMITS.items():
        for style in ("iso", "text", "us"):
            for days, outcome in ((limit, ON_TRACK), (limit + 1, STUCK)):
                m = rng.choice(MANAGERS)
                apps.append(App([g.row(manager=m, status=status, date_=g.ago(days, style))],
                                outcome, manager=m if outcome == STUCK else ""))
    # Days = 0 (status date = report date) is valid and on track.
    for _ in range(6):
        apps.append(App([g.row(manager=rng.choice(MANAGERS), status=rng.choice(OPEN_STATUSES),
                               date_=g.ago(0))], ON_TRACK))

    # Exact and equivalent duplicates of clean applications; some triplicates.
    for _ in range(300):
        apps.append(g.with_duplicates(g.clean(), exact=True))
    for _ in range(600):
        apps.append(g.with_duplicates(g.clean(), exact=False))
    for _ in range(50):
        apps.append(g.with_duplicates(g.clean(), exact=False, copies=2))
    # Exact duplicates of review items (blank/invalid dates compare by text).
    for _ in range(60):
        apps.append(g.with_duplicates(
            g.field_problems(rng.choice(["ok", "unknown"]), True,
                             rng.choice(["blank", "invalid"])), exact=True))

    # Conflicts; some also carry an exact duplicate of their first row,
    # emitted after it (A, A', B): one duplicate removed, still one conflict.
    for i in range(250):
        app = g.conflict()
        if i < 30:
            app.rows.insert(1, dict(app.rows[0]))
            app.duplicates += 1
        apps.append(app)

    # Missing identity: singles, identical pairs (never merged), and both blank.
    for _ in range(120):
        apps.append(g.no_identity(True, False))
    for _ in range(80):
        apps.append(g.no_identity(False, True))
    for _ in range(10):
        apps.append(g.no_identity(True, True))
    for blank_email in [True] * 30 + [False] * 20:
        a = g.no_identity(blank_email, not blank_email)
        apps.append(a)
        apps.append(App([dict(a.rows[0])], a.outcome, a.reasons))

    # Every combination of status / manager / date problems (multi-reason items).
    for status_kind in ("ok", "missing", "unknown", "rejected"):
        for mgr_blank in (False, True):
            for date_kind in ("ok", "blank", "invalid"):
                if status_kind == "ok" and not mgr_blank and date_kind == "ok":
                    continue                                   # that's just a clean app
                for _ in range(30):
                    apps.append(g.field_problems(status_kind, mgr_blank, date_kind))

    # Blank candidate name: still stuck / on track.
    for _ in range(150):
        apps.append(g.clean(rng.choice([STUCK, ON_TRACK]), name=""))

    # Same candidate, several jobs: separate applications.
    for _ in range(200):
        email, name = g.email(), g.name()
        for job in rng.sample(JOBS, rng.randint(2, 3)):
            apps.append(g.clean(email=email, name=name, job=job))

    # Fill with clean applications up to n_rows.
    used = sum(len(a.rows) for a in pinned + apps)
    while used < n_rows:
        apps.append(g.clean())
        used += 1

    rng.shuffle(apps)
    return pinned + apps


def _emit(apps: list[App], rng: random.Random) -> list[dict]:
    """Interleave rows: an application's first row sits at its position; its
    later rows (duplicates, conflict partners) land somewhere after it,
    always in their planned relative order."""
    keyed = []
    for pos, app in enumerate(apps):
        key = float(pos)
        for i, r in enumerate(app.rows):
            if i:
                key += rng.uniform(0.01, 300.0)
            keyed.append((key, pos, i, r))
    keyed.sort(key=lambda t: t[:3])
    return [r for *_, r in keyed]


def _tally(apps: list[App]) -> Expected:
    e = Expected()
    by_mgr: Counter = Counter()
    reasons: Counter = Counter()
    for a in apps:
        e.input_rows += len(a.rows)
        e.duplicates_removed += a.duplicates
        e.applications += 1
        if a.outcome == STUCK:
            e.stuck += 1
            by_mgr[a.manager] += 1
        elif a.outcome == ON_TRACK:
            e.on_track += 1
        elif a.outcome == REJ:
            e.rejected += 1
        else:
            e.needs_review += 1
            reasons.update(a.reasons)
            if "CONFLICT" in a.reasons:
                e.conflicts += 1
    e.rows_in_applications = e.input_rows - e.duplicates_removed
    e.stuck_by_manager = dict(sorted(by_mgr.items()))
    e.review_reason_counts = dict(sorted(reasons.items()))
    return e


def generate(n_rows: int = 12_000, seed: int = 20261201,
             report_date: date = date(2026, 12, 1)) -> tuple[bytes, Expected]:
    rng = random.Random(seed)
    g = _Gen(rng, report_date)
    apps = _plan(g, n_rows)
    rows = _emit(apps, rng)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(HEADER)
    for r in rows:
        w.writerow([r[f] for f in FIELDS])
    return buf.getvalue().encode("utf-8"), _tally(apps)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python tests/make_large.py OUT.csv [N_ROWS] [SEED]")
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 12_000
    s = int(sys.argv[3]) if len(sys.argv) > 3 else 20261201
    data, expected = generate(n, s)
    with open(sys.argv[1], "wb") as f:
        f.write(data)
    print(json.dumps(expected.to_dict(), indent=2))
