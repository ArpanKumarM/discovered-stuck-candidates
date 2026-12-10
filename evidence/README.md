# Verification evidence

How the tool was checked, and what hasn't been checked yet. The agent session logs, submitted separately, show the process in full. They carry only limited privacy redactions; see `SUBMISSION.md`.

## Contents
| Folder | What it shows | When recorded |
|---|---|---|
| `01-tests/pytest-python3.12.txt`, `pytest-python3.13.txt` | Full test run, test by test, on two Python versions: **315 passed on each** | 2026-12-10, final application code. The 3.13 run found a test that only passed on 3.12; that test was fixed first (see `SUBMISSION.md`) |
| `02-sample-and-messy/` | Command output and the generated report for the sample file and for our messy test file (`tests/fixtures/messy_export.csv`) | 2026-12-09, final application code (`bca17d2`; unchanged since `e787724`). Both reports are byte-identical to the ones reviewed earlier |
| `03-large-file/large-12k-results.txt` | 12,000-row generated file: counts compared with the generator's own independent tally, plus timing | 2026-12-09, final application code (`bca17d2`) |
| `04-clean-environment/` | Setup from the submission zip by following the README's Mac steps in an empty environment, then the tests in a fresh venv. Includes the scripts used | 2026-12-09, code `e787724` plus the README from `78f10d7` |
| `05-screenshots/` | The report in a browser (Chromium via Playwright) | 1–4: after the last visible change. 5–7: an earlier version, before emails were added to messages; the copy behaviour shown is unchanged |
| `06-codex-audit/` | An independent review by a second agent: its scripts and raw results, and what we fixed. See `CODEX_AUDIT.md` | Codex's run was on `df39f46`, before the fixes |

## Key results
- **Sample:** 47 rows = 1 duplicate removed + 46 rows in 44 applications. 18 stuck (Dana Wu 13, Mike Torres 5), 16 needs review (5 of them already over the limit), 6 on track, 4 rejected. These counts and the per-manager split match the expected results written in the DoD before any code existed (tag `dod-baseline`, AC1–AC6). The over-limit detail was added later.
- **12,000 rows:** every count matches the generator's tally, including stuck per manager across 6 managers. The whole command took 0.22–0.23 s (limit: 10 s).
- **Clean setup:** from extracting the zip to the sample report took 0.22 s of command time. A fresh venv, the pytest download and the full test run took 5.7 s.
- **Copying:** in Chromium, a copied message read back from the system clipboard matched the text box exactly (2,269 characters). With the clipboard API switched off, the fallback copied the subject exactly (screenshots 5–6). Codex confirmed both independently. You also tested the copy button by hand in your own browser.

## Tested
- **Rules and counts:** every rule and outcome in the DoD, checked on the sample, a hand-worked messy file and the 12,000-row generated file.
- **Messy input:** blanks, three date formats, invalid and future dates, duplicates, conflicts, the same person applying to several jobs, reordered and extra columns, repeated headers, a BOM, CRLF line endings, damaged rows, an empty file, and binary or non-UTF-8 files.
- **Never losing a file:** files appearing during or right at the end of a run, a folder without hard-link support, a failed cleanup, a symlink loop, and a pipe or folder given as the export. Where a real situation can't be staged reliably, it is simulated in the tests.
- **Safety and privacy:** candidate data can't inject markup or script, the page loads nothing external, and each manager's message contains only their own candidates.
- **In a browser:** navigation, filters, expanding items, copying and phone width.

## Not tested
- **A fresh machine or Windows.** The clean-environment run used the development Mac with an empty environment. Installing Python and the clicking steps (double-click the zip, open Terminal, drag the folder in) weren't timed or performed. No Windows step has been run.
- **The 10-minute setup target (AC21)** hasn't been timed with a newcomer on a clean machine.
- **Other Python versions:** tests ran on 3.12 (3.12.2; plus 3.12.5 in the clean-environment run) and 3.13 (3.13.8) only. 3.10 and 3.11 were not run, and other runs used 3.12 only.
- **Other browsers:** checks were in Chromium plus your own browser for copying. Safari, Firefox and Edge weren't checked separately.
- **Real data and real use:** only the sample and synthetic files were used. We don't know how real exports vary, or whether the export includes older active applications. The office manager hasn't used the tool, so **no time saving has been measured**. The limits (2, 3 and 7 days) and next actions aren't yet confirmed by the customer.
- **Real drives without hard links** (some network drives, FAT/exFAT USB sticks) were simulated only.
- **Accessibility** (screen readers, keyboard-only use) wasn't checked.
- **Performance** was measured on one machine (Apple M3 Pro).
