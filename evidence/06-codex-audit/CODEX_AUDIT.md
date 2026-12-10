# Independent review by a second agent (Codex)

After the first complete version (commit `df39f46`, 271 tests passing), the code was handed to a separate agent, Codex, with no shared context, to try to break it. All its tests had passed. It still found real bugs.

## What is in this folder
- `scripts/`: Codex's probes, unchanged:
  - `audit.py`: the main probe set;
  - `stress.py`: same-email stress at 300, 600 and 1,200 rows;
  - `browser.cjs`: a headless-browser check of the page.
- `results/`: their output, unchanged:
  - `results.json`, `stress-*.json` and `browser-results.json`;
  - `sample-before-fixes-codex-browser.png`, Codex's screenshot of the report as it was then.
- `repro-inputs/`: the small CSV files the probes wrote.
- **Left out:** Codex's large generated files (a 12k CSV and its 8 MB report, two 131 KB CSVs) and the report pages it generated, all of which `audit.py` recreates. Also left out are a named pipe and a symlink loop the probes created deliberately.

Codex ran these against `df39f46`. **Before** values below come from `results/` unless marked *(our repro)*: before fixing anything, we reproduced each finding with our own script and got the same results. **After** values come from our re-run of those reproductions on the fixed code, recorded in the agent session logs.

## Bugs found and how we fixed them
| Finding | Before | Fix | After | Regression test |
|---|---|---|---|---|
| **A file appearing at the output path during a run was overwritten** | `output_race`: exit 0, unrelated file destroyed | The final save uses `os.link`, which refuses atomically if the name is taken. A taken name gets `… (2).html` | Unrelated file kept; report saved as `race (2).html` | `test_file_appearing_during_processing_is_not_overwritten`, `test_file_appearing_at_the_final_step_is_not_overwritten` |
| **Notes grew quadratically when many rows share one email** | `stress-1200.json`: 39 million characters of notes, 40 MB page from 84 KB of input | Each candidate's applications are stored once and the page links to them | 0 repeated note characters. Codex's own input (1,200 rows, blank job titles): 1.2 MB page, growing linearly (12,000 rows: 11.8 MB, each row a genuine review item). 12,000 rows with distinct jobs: 3.0 MB, about 0.2 s | `test_candidate_groups_scale_linearly_with_shared_email`, `test_12k_rows_sharing_one_email_stay_linear` |
| **"Applied for more than one job" when the job titles were blank** | `missing_job_multi_job_claim`: true | Only two or more different, known job titles count | false | `test_missing_job_titles_are_not_claimed_as_multiple_jobs`, `test_unknown_job_titles_never_make_a_multi_job_group` |
| **Duplicate optional or unknown headers silently dropped a column** | `duplicate_extra_headers`: the second column's values vanished | Any repeated column name stops the run with a clear message | `The column "Assessment Score" appears more than once…` | `test_duplicate_optional_column_is_error`, `test_duplicate_unknown_column_is_error` |
| **A conflict hid its other data problems** | `conflict_hidden_problems`: reasons `[conflict]` | Conflicts list every problem found in any of their rows | `conflict, unknown_status, missing_manager, missing_date, invalid_date` | `test_conflict_hidden_problems_regression` |
| **Python's hidden csv limit rejected long fields** | `ignored_column_length_131073`: exit 2 with a misleading "misplaced quote" error | Limit raised | 131,073 and 1,000,000 characters read in full | `test_very_long_cell_is_read` |
| **A symlink loop at `--out` crashed** | `symlink_loop`: exit 1, Python traceback | Filesystem errors become plain messages | exit 2, `Error: … points back to itself` | `test_symlink_loop_at_out` |
| **A named pipe as the export blocked forever** *(our repro)* | Hung waiting for input | The export must be a regular file | exit 2, clear message | `test_export_is_a_named_pipe` |
| **Same name, same job: indistinguishable in a manager's message** | `same_name_cli`: two identical lines | Messages show each candidate's email | Lines differ by email | `test_message_includes_candidate_email_so_namesakes_can_be_told_apart` |

## Findings we deliberately left
- **Stray quote inside an unquoted field** (`unquoted_misplaced_quote`). A value like `2026-11-20"junk` is read as text. It then fails the date check and lands in Needs review, so nothing is lost or guessed. We decided to leave it.
- **Reordered columns give different HTML** (`column_shuffle`: counts equal, `html_identical` false). The only difference is the order of the "columns not used" list. We agreed the requirement is identical outcomes and messages, not identical HTML, and updated AC13 and its test (`test_reordered_columns_give_identical_outcomes_and_messages`).

## What Codex checked and found working
- The 12k independent file: all eight counts matched Codex's own independent expectations (`independent_12k_counts`).
- 504 date-limit boundary checks across leap years, year ends and all three date formats.
- 200 randomly built valid CSV files read back value for value.
- In a real browser (`browser-results.json`):
  - script and HTML in candidate data did not run;
  - the page made no network requests;
  - no manager's message contained another manager's data;
  - copying preserved the text exactly, with both the clipboard and the fallback.

## Later review rounds (no files)
These were reported to us in conversation. We have no files from them.
- **Round 2:** Codex confirmed most fixes but found the hard-link *fallback* still unsafe. After a failed write it deleted the target path, which by then could be someone else's file, and a half-written report could be visible under the final name. We removed the fallback: where a folder can't save atomically, the run now fails and nothing is published (`test_fails_cleanly_where_hard_links_are_not_supported`, `test_no_exclusive_create_fallback_exists`).
- **Also fixed in round 2:**
  - a failed temp-file cleanup after a successful save is now a warning, not a false "No new report was generated";
  - the unrecognised-status label on conflicts now shows every row's status, not just the first row's;
  - AC13 reworded.
- **Round 3:** Codex verified the remaining fixes and reported no blockers.
