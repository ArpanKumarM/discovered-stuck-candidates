# Submission: stuck candidates report

## Where to find everything
| What | Where |
|---|---|
| The tool and how to run it (written for the office manager) | `README.md`; code in `stuck_report/`, tests in `tests/` |
| Definition of done and customer questions | `DEFINITION_OF_DONE.md`. Questions are in §7, along with your reply |
| The DoD as written before any code | Tag `dod-baseline` (commit `e649797`): `git show dod-baseline:DEFINITION_OF_DONE.md`. Later changes: `git log -p DEFINITION_OF_DONE.md` |
| Evidence that it works, and what wasn't tested | `evidence/README.md` |
| What I'd build next, and reuse across customers | `NOTE.md` |
| Agent session logs | Supplied separately as a ZIP, not in this repository. Contents: Claude Code (main session, a short earlier session, 7 subagent transcripts) and Codex (one session with 4 review rounds, plus its built-in approval reviewer). **The logs carry limited privacy redactions** of information unrelated to this exercise: a personal email address, account IDs, the names of other personal projects, the machine hostname, and the descriptions of unused connectors that the tools inject automatically. Each is replaced by a labelled placeholder such as `[REDACTED_PERSONAL_EMAIL]`. **No development history was removed:** every prompt, response, mistake, correction, tool call, tool result, test run and review is still there, in the original order and JSONL structure. The unredacted originals are preserved. `REDACTION_MANIFEST.md` in the ZIP lists the redacted categories and counts, and the checks run against the originals. |

## Assumptions
You asked me to continue with my own assumptions and discuss them in the feedback round. I've treated that as approval to proceed, not as confirmation of the assumptions. The main ones (DoD §3–§4, marked [A]):
- **Stuck** means more than 2 days in Assessment Completed, more than 3 in Interview Requested, or more than 7 in any other active status. The 7 comes from your "more than a week"; the 2 and 3 are my proposals, as are the suggested next actions.
- **Rows:** each row is the current state of an application (email + job title), and Status Date is when that status began.
- **Rejected** needs no follow-up. Scores are ignored.
- **Data problems are never guessed.** A missing manager or date, an unrecognised status or a conflicting record goes to Needs review. Exact duplicates are removed and reported.
- **Slash dates** are US month/day.
- **The export** may not contain every active application. That's still an open question (DoD §7, Q1).

## How the work was split
1. **Claude Code (main session)** profiled the sample, drafted the DoD and architecture with me, and built the shared data models and date parsing. It then integrated everything, built the command-line tool and the report, and reviewed each subagent's work.
2. **Five Claude subagents, in parallel**, each owned one module and its tests: reading the file, matching records, rules, the report, and a 12,000-row test-file generator. The generator works out its expected counts independently, without the tool's code. The shared models were frozen while they worked.
3. **Two more subagents, in parallel**, fixed the file-reading and file-saving bugs found by the adversarial review. Meanwhile the main session fixed the rules and report findings.
4. **Codex, independently**, in four rounds: a DoD review before any code, adversarial testing of the finished tool, then two rounds verifying the fixes.
5. **I** made the decisions, checked the reports and the copy button myself in a browser, and passed each Codex finding back to Claude. I also used ChatGPT to help plan and review the agent work.

## Mistakes caught, and how they were fixed
| Mistake | Caught by | Fix |
|---|---|---|
| The DoD let scores, extra columns and equivalent date formats create false conflicts, and didn't define how overlapping problems combine | Codex DoD review | DoD rewritten before any code was written |
| A line of only commas was skipped as blank | Me, with ChatGPT's help, reviewing the subagent's work | Now a record sent to Needs review, with a regression test |
| A failed run deleted the previous report | Me, with ChatGPT's help | The existing report is now kept, and the tool says so |
| Copy button off-screen, review rows cramped on phones, and more | Browser checks with Playwright | Layout fixed and rechecked |
| Unrecognised statuses ("Hired") told the customer to change a possibly correct status | Me, with ChatGPT's help | Now asks her to check it and tell us whether to recognise it |
| A file appearing while the tool ran could be overwritten; notes grew quadratically with repeated emails; and others (9 issues in all, one found while reproducing Codex's) | Codex adversarial testing | All fixed with regression tests. Details: `evidence/06-codex-audit/CODEX_AUDIT.md` |
| The overwrite fix's fallback was itself unsafe: written by a subagent and accepted in Claude's review | Codex verification round | Fallback removed; the tool now refuses to save rather than risk a file |
| One test only passed on Python 3.12 | Final check on 3.13 | Test now accepts either safe outcome, and both versions pass |

## Results
- **Tests:** 315 pass on Python 3.12 and 3.13.
- **Sample:** 18 stuck (Dana Wu 13, Mike Torres 5), 16 needs review, 6 on track and 4 rejected, matching the counts set in the DoD before building.
- **12,000 rows:** every count matches the generator, in about 0.2 seconds.
- **Not verified:** a fresh machine, Windows, Python 3.10–3.11, real exports, real use by the office manager, and any time saving. See `evidence/README.md`.
