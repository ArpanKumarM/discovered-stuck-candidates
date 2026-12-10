# Definition of Done: Stuck Candidates Report

**Status:** draft, 2026-12-09.
- **[C]** marks something confirmed by the customer's request or the exercise brief.
- **[A]** marks a working assumption that holds until the customer (Fletcher) replies to §7.

## 1. The problem [C]

Every Monday, the office manager of a 60-person home services company exports last week's applicants from Discovered. She spends about two hours working out which candidates are stuck, then emails each hiring manager their list.

**Done means:** she runs one command on the export and opens a local HTML page. The page holds:
- a ready-to-copy message for each hiring manager;
- a short list of records she needs to fix or decide on.

Every input row is accounted for. Nothing is silently dropped or invented.

## 2. Confirmed requirements [C]

1. **Input:** the weekly CSV export.
2. **Output:** one list per hiring manager. Each stuck candidate shows why they are stuck, how many days they have been stuck, and a suggested next action. The output format is our choice, with a reason.
3. **"Stuck" starts from three cases:**
   - finished the assessment, but nobody called;
   - invited to interview, but never booked;
   - in one status for **more than a week**.
4. **Messy exports:** the tool copes with each of these and tells the user about it:
   - blank fields;
   - dates in mixed formats;
   - duplicate candidates;
   - the same person applying to two jobs;
   - columns in a different order, or unknown columns;
   - an empty file;
   - a file of 10,000+ rows.
5. **Setup:** runs on a fresh machine from the README in **under 10 minutes**. The office manager can follow the README.

## 3. Rules

### 3.1 Reading the file
- **Encoding:** UTF-8, with or without a BOM. Any other encoding stops the run with a plain-English message.
- **Headers:** matched by name, ignoring case and spaces at either end, so column order doesn't matter.
  - **Required columns:** Candidate Name, Email, Job Title, Hiring Manager, Status, Status Date.
  - **Optional and unknown columns** (including Assessment Score) are carried along but never affect results. Their names are listed in the summary.
- **Header problems stop the run** with a message naming the column:
  - a required column is missing;
  - any column name appears twice (required, optional or unknown), since one copy's values would otherwise be lost. A blank header cell is kept as "(unnamed column N)".
- **Long values** are read in full; no hidden field-length limit applies.
- **Damaged rows:** a row with the wrong number of fields becomes an application in **Needs review** (`UNREADABLE_ROW`). It shows its line number and raw text, and is never dropped.
- **Unreadable files:** if the CSV structure can't be recovered, the run **stops with a clear message**, including the line number where known, and produces no partial report. The tool doesn't guess. Examples:
  - a quote that is never closed;
  - binary content;
  - no header row.
- **Blank lines** are skipped and counted.
- **Empty files:** a 0-byte file, a whitespace-only file or a header-only file produces a page saying *"This export contains no applicants."* The run doesn't fail.
- **Dates:** three formats are accepted.
  - `2026-11-12`
  - `12 Nov 2026`
  - `11/12/2026` (US month first **[A]**)

  Anything else, an impossible date, or a date after the report date is **invalid**. It is never reinterpreted.

### 3.2 Application identity, duplicates and conflicts
- **Application identity:** **Email** plus **Job Title**. **[A]**
  - **Email:** trimmed and lowercased only.
  - **Job Title**, and Candidate Name, Hiring Manager and Status when compared: trimmed, extra inner spaces collapsed, case ignored.
- A row with a blank Email or Job Title has **no identity**. It is its own application, and it is never treated as a duplicate of another row, merged with one, or put in conflict with one.
- **Comparing rows with the same identity**, only these fields count:
  - Candidate Name, Hiring Manager and Status: trimmed, extra inner spaces collapsed, ignoring case;
  - Status Date: two **valid** dates are compared by parsed date, so `2026-11-12` = `12 Nov 2026` = `11/12/2026`. Invalid or blank dates are equal only if their trimmed text is identical. Two different invalid dates are **not** equivalent, and a valid date never equals an invalid or blank one.

  Scores and unknown columns are ignored.
- **Duplicate:** every compared field is equal. One row is kept (the first in the file), and the others are counted as *duplicate removed*. If an ignored field differs (for example, the score), a warning shows both values.
- **Conflict:** any compared field differs. The application goes to **Needs review**, showing every row side by side, and lists every data problem found in any of its rows (missing manager, invalid date, unknown status and so on) as well as the conflict. The tool doesn't pick a winner. **[A]** *(We'll revisit once the customer replies.)*

### 3.3 Outcomes: each application gets exactly one
These checks run **in order**, and the first one that matches sets the outcome. A Needs review item still lists **every** reason that applies, not just the first.

| Order | Condition | Outcome |
|---|---|---|
| 1 | Unreadable row, or blank Email or Job Title | **Needs review** |
| 2 | Conflicting rows | **Needs review** |
| 3 | Status blank or not one of the 7 known statuses | **Needs review** |
| 4 | Status = Rejected | **Rejected**: counted only, never messaged **[A]** |
| 5 | Hiring Manager blank, or Status Date blank or invalid | **Needs review** (days in status shown where known) |
| 6 | Days in status over the limit (§3.4) | **Stuck**: goes in that manager's message |
| 7 | Otherwise | **On track**: counted only |

**Row accounting:** input rows = duplicates removed + rows in applications. Applications = Stuck + On track + Rejected + Needs review.

### 3.4 Stuck limits and wording
Days in status = calendar days from the Status Date to the **report date**. The report date defaults to today and can be overridden; it is printed on every output. **[A]**

| Status | Stuck when days in status are | Suggested next action **[A]** |
|---|---|---|
| Assessment Completed | > 2 **[A]** | Check whether the candidate has been contacted; if not, call to arrange an interview. |
| Interview Requested | > 3 **[A]** | Check whether a time was booked; if not, contact the candidate. |
| New candidate | > 7 **[C]** | Review the application: send the assessment or decline. |
| Send Assessment | > 7 **[C]** | Check the assessment was sent and completed. |
| Interview Scheduled | > 7 **[C]** | Confirm the interview took place and update the status. |
| Offer Sent | > 7 **[C]** | Follow up on the offer. |

- **Factual wording only.** The reason states what the data shows, for example *"In Assessment Completed for 19 days (limit 2)"*. It never claims anything happened or didn't happen, such as "nobody called".
- **Scores never affect outcomes.**
- **The pipeline isn't assumed to be linear.** A move back to an earlier stage is not an error.

### 3.5 Warnings: may overlap, never change an outcome
| Warning | Where it is shown |
|---|---|
| Candidate name missing (shown by email) | Message and page |
| Same email appears in other applications | Office-manager page only |
| Duplicate removed; ignored fields differed | Page summary |
| Unknown columns ignored; blank lines skipped | Page summary |

### 3.6 The output
- **What it is:** one self-contained local **HTML file**. Nothing is sent anywhere, and there is no email integration. It works offline.
- **Why HTML:** she can review everything in one place, then copy each message into her usual email.
- **Never overwrites a file.** If the report's name is already taken (an earlier report or any other file, even one appearing while the run is in progress), the report is saved under a new numbered name, e.g. `stuck-candidates-2026-12-01 (2).html`, and she is told. If the folder can't save a file safely (atomically, without risk to other files), the run fails with a clear message instead. A failed run writes nothing.
- **What the page contains, in order:**
  1. a header with quick links, and **summary cards** (stuck, needs review, on track, rejected);
  2. one **message per manager**: a ready-to-copy subject and message, each with a copy button that confirms when copied, and the stuck candidates sorted by days in status. Each candidate is shown by name **and email**, so two people with the same name, even for the same job, can be told apart. Messages come first so she reaches them without scrolling past review items;
  3. **Needs review**: applications already **over the limit but not in any message** listed first (see below), then common issues highlighted (for example, every Electrician application lacking a manager), filters by problem, and compact expandable items (line number(s), the problem, what to fix), with conflicts first and open;
  4. notes for the office manager only (candidates with applications for two or more different, known job titles, listed once per candidate; blank job titles never count as another job);
  5. file details and the row accounting.
- **Over the limit, but in Needs review:** an item whose status is recognised, whose date is valid and whose days in status exceed the limit is highlighted, with what blocks it from a message (for example, no hiring manager). It stays counted in **Needs review only**, never also in Stuck; the summary card adds "incl. N over the limit". Conflicts and unreadable rows are never highlighted this way, because over-the-limit isn't established for them.
- **An unrecognised status is never treated as wrong.** She is asked to check it and to tell us whether the report should recognise it, not to change it.
- **A manager's subject and message contain only that manager's applications.** That rules out notes about a candidate's other jobs, review items, and other managers' names or candidates.
- **All CSV values are HTML-escaped.** No input can inject markup or script, and the page loads no external resources.

## 4. Assumptions to confirm [A]
1. Each row is the current state of an application, not one event in a history.
2. Status Date is the date the application entered its current status.
3. Slash dates are US month first.
4. The 2-day and 3-day limits and the next actions are our proposals.
5. Rejected needs no follow-up.
6. Conflicting records need a human decision. No automatic winner for now.

## 5. Acceptance criteria

These use `data/sample.csv` with the report date set to **2026-12-01**, unless stated otherwise.

### Sample file
- **AC1. Every row is accounted for:**
  - **47 rows** = 1 duplicate removed (line 47 = line 5) + 46 rows in **44 applications**.
  - **44 applications** = 18 Stuck + 6 On track + 4 Rejected + 16 Needs review.
- **AC2. Dates:** 20 ISO, 13 textual and 9 slash dates parse. Line 9 reads as 12 Nov 2026. 5 dates are blank and none are invalid.
- **AC3. Needs review: 16 applications.** By reason (a review item can have more than one; line 45 has both missing manager and missing date):

| Reason | Count | Lines |
|---|---|---|
| Conflict | 2 | Rosa Lopez / Plumber (lines 6 and 48); Tara Reyes / HVAC Technician (lines 24 and 25), both rows shown |
| Missing manager | 10 | all Electrician |
| Missing date | 5 | lines 3, 4, 20, 45, 46 |

- **AC4. Stuck: 18.** Dana Wu has 13 and Mike Torres has 5. Each shows the candidate's name and email, the status, days in status, limit and next action in factual wording.
- **AC4a. Over the limit in Needs review: 5** (lines 10, 18, 21, 22, 32; all Electrician, no manager) are highlighted. Stuck stays 18 and Needs review stays 16. Neither conflict is highlighted.
- **AC5. Rejected: 4** (lines 11, 29, 31, 38), not in any message.
- **AC6. On track: 6** (lines 12, 16, 17, 19, 23, 30).
- **AC7. Other jobs:** the 5 candidates with more than one job (Lena Lee, Rosa Lopez, Eli Kim, Pia Lee, Ivan Santos) are noted on the office-manager page only.
- **AC8. Default date:** with no override, the report date is today and appears on the page.

### Robustness (small test files)
- **AC9. Limits:** for each limit, the limit itself isn't stuck and the limit + 1 is.
- **AC10. Ignored differences:**
  - Rows that differ only in score, an unknown column or the date's format are a **duplicate**, not a conflict, and a warning shows the differing values.
  - Changing any score changes no outcome.
- **AC11. Missing identity:** two otherwise identical rows with a blank Email stay **two** Needs review items. The same applies to a blank Job Title.
- **AC12. Several problems at once:** a row with an unknown status, no manager and no date is one Needs review item listing all three reasons. A blank name is still Stuck or On track, with a warning.
- **AC13. Columns:**
  - With columns shuffled, **every application outcome, reason and count, and every manager's subject and message, is identical**. The HTML itself need not be byte-identical (for example, ignored columns are listed in file order).
  - With 2 unknown columns added, **every application outcome and count is unchanged**, and the summary names the ignored columns. The HTML may differ only by that warning.
  - With Status missing, or Status appearing twice, the run stops with a message naming "Status".
- **AC14. Damaged files:**
  - A file with a BOM gives the same result as without.
  - A row with too many or too few fields becomes `UNREADABLE_ROW` and still counts.
  - A field in quotes containing commas or line breaks is read correctly.
  - A non-UTF-8 file stops the run with a clear message.
  - A file with a quote that is never closed, or with binary content, stops with a clear message. No report file is written.
- **AC14a. Invalid dates aren't equal:** two rows for the same application with dates `31/31/2026` and `99/99/2026` are a **conflict**, not a duplicate. Two rows both with `31/31/2026` (same text) are a duplicate.
- **AC15. Empty files:** a 0-byte file, a whitespace-only file and a header-only file each show "no applicants" without an error.
- **AC16. Bad dates:** `13/01/2026`, `2026-02-30` and a date after the report date are reported as invalid, never guessed.
- **AC17. Safe output:** a Candidate Name of `<script>alert(1)</script>` appears as plain text, and nothing runs.
- **AC18. Message privacy:** in a test file where one candidate applies to jobs under two managers, neither manager's message mentions the other application.

### Scale and setup
- **AC19. Large file:** a generated **12,000-row** file with known expected counts finishes in **under 10 seconds** on a standard laptop. It mixes all 3 date formats, duplicates, conflicts, blanks, unknown statuses and at least 5 managers, and every count matches.
- **AC20. Repeatable:** the same input and report date give byte-identical output. The input file is never modified.
- **AC21. Setup time:** someone new to the project, on a clean machine, follows only the README and produces the sample report in **under 10 minutes**, timed. No API keys or accounts are needed.

## 6. Submission checklist
*Status as of 2026-12-10.*
- [x] Repo (or zip) with code and a README the office manager can follow. *(Not yet pushed or packaged.)*
- [x] README states the output format and why.
- [x] This Definition of Done, written before building (tag `dod-baseline`), with the customer questions.
- [x] Short write-up for Discovered (`SUBMISSION.md`).
- [x] Evidence: test output, plus screenshots or a recording against the sample file **and** messy test files (`evidence/`).
- [ ] Agent session logs (Claude Code and the Codex reviews), with all development history intact and only limited privacy redactions of unrelated information (listed in the logs' redaction manifest; originals preserved). *Collected and redacted outside the repo; not yet sent.*
- [x] Half-page note: what we'd build next, and what can be reused across the other 200 customers (`NOTE.md`).
- [x] Only made-up data in the repo and evidence. *(Scanned for credentials and personal data before committing.)*
- [ ] Timed fresh-machine setup recorded (AC21). *Partly: a clean environment on the development Mac only (`evidence/04-clean-environment/`). Not a fresh machine, and not Windows.*
- [ ] Revision after feedback: changes made and any pushback, explained.

## 7. Questions for the customer
1. **Export coverage:** does the Monday export contain everyone still in progress, or only people who applied last week? If it's the latter, candidates stuck from earlier weeks never appear.
2. Is each row the current state of an application, or one event in a history? Can someone re-apply to the same job?
3. Rosa Lopez / Plumber and Tara Reyes / HVAC Technician each have two different records. Which is correct, and how should we decide in future?
4. Are 2 days (after the assessment) and 3 days (after the interview request) right? Should Interview Scheduled or Offer Sent have their own limits?
5. For Interview Scheduled, is the date when the interview was booked, or when it takes place? Does "Send Assessment" mean the assessment still needs sending, or that it was sent?
6. Who manages Electrician applicants? All 10 rows are blank.
7. Are slash dates always month first? Are there statuses we haven't seen (Hired, Withdrawn, On Hold)?

**Customer response (Fletcher, 2026-12-10):** he asked us to continue with our own assumptions, document them in the write-up, and discuss them in the feedback round. This approves *continuing* on our assumptions; it does not confirm the assumptions themselves. He also said he liked our approach to candidates with no hiring manager: they go to Needs review, no manager is guessed, and any already over the limit are highlighted. The questions above are still open, and everything marked **[A]** remains an assumption.
