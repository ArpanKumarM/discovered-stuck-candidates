"""Expected results for data/sample.csv at report date 2026-12-01.

Copied from DEFINITION_OF_DONE.md §5 (AC1-AC7). The end-to-end test asserts
the tool reproduces these exactly. Line numbers are physical file lines
(header = line 1).
"""

from datetime import date

REPORT_DATE = date(2026, 12, 1)

ACCOUNTING = dict(
    input_rows=47, duplicates_removed=1, rows_in_applications=46,
    applications=44, stuck=18, on_track=6, rejected=4, needs_review=16,
)

DUPLICATES = {47: 5}                       # removed line -> kept line
CONFLICT_LINES = [(6, 48), (24, 25)]       # Rosa Lopez / Plumber, Tara Reyes / HVAC Technician

DATE_FORMATS = dict(iso=20, text=13, slash=9, blank=5, invalid=0)
BLANK_DATE_LINES = [3, 4, 20, 45, 46]

MISSING_MANAGER_LINES = [8, 10, 18, 21, 22, 28, 32, 35, 40, 45]   # all Electrician
REJECTED_LINES = [11, 29, 31, 38]
ON_TRACK_LINES = [12, 16, 17, 19, 23, 30]

STUCK_BY_MANAGER = {
    "Dana Wu": [2, 9, 14, 15, 33, 34, 36, 37, 39, 41, 42, 43, 44],
    "Mike Torres": [5, 7, 13, 26, 27],
}

# Review items that are not conflicts, with whether they are over the limit
REVIEW_OVER_LIMIT = dict(yes=5, no=4, not_evaluable=5)

MULTI_JOB_CANDIDATES = {
    "lena.lee@example.com": 3,
    "rosa.lopez@example.com": 2,
    "eli.kim@example.com": 2,
    "pia.lee@example.com": 2,
    "ivan.santos@example.com": 2,
}
