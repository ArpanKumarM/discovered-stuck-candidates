# Stuck candidates report

Each week, this tool reads the applicant export from Discovered and makes one page that shows:

- **Stuck:** candidates who have been in the same status longer than the limit, grouped by hiring manager, with a ready-to-copy email for each manager;
- **Needs review:** records the tool couldn't check, each with what to fix in Discovered;
- **On track** and **Rejected:** counted, with nothing for you to do.

It runs on your own computer. Nothing is uploaded or sent anywhere, and it needs no account or API key.

## One-time setup

You need **Python 3.10 or newer**. It has been tested with Python 3.12 and 3.13, so installing the current version is the safest choice. The tool needs nothing else.

### Get the tool
You'll receive the tool as a zip file. If you were sent a GitHub link instead, open it, click the green **Code** button and choose **Download ZIP**.
- **Mac:** double-click the zip file. A folder with the same name appears next to it.
- **Windows:** right-click the zip file, choose **Extract All…**, then **Extract**.

Move the extracted folder somewhere you'll find it again, such as Documents. Inside it you should see `README.md`, a `stuck_report` folder and a `data` folder. That folder is "the tool's folder" in the steps below.

### Mac
1. Download Python from <https://www.python.org/downloads/> and run the installer. Don't rely on the Python that comes with macOS, which may be older than 3.10.
2. Open **Terminal**: press Cmd+Space, type "Terminal", then press Enter.
3. Type `cd ` (with a space after it), drag the tool's folder into the Terminal window, then press Enter.
4. Check it works:
   ```
   python3 -m stuck_report --help
   ```

### Windows
1. Download Python from <https://www.python.org/downloads/> and run the installer. On the first screen, tick **"Add python.exe to PATH"**.
2. Open the tool's folder in File Explorer. Click the address bar, type `cmd` and press Enter. A Command Prompt opens in that folder.
3. Check it works:
   ```
   py -m stuck_report --help
   ```

## Every week

1. In Discovered, export the applicants as a CSV file.
2. Open Terminal (Mac) or Command Prompt (Windows) in the tool's folder, as in setup.
3. Run the tool on your export. On a Mac you can type the command up to the space, then drag the CSV file in to fill in its path.

   Mac:
   ```
   python3 -m stuck_report ~/Downloads/applicants.csv
   ```
   Windows:
   ```
   py -m stuck_report "C:\Users\you\Downloads\applicants.csv"
   ```
4. Open the report. The tool prints its exact location on the **"Report written:"** line, so always open that file. Reports go in the **`reports`** folder inside the tool's folder and are named after the report date, for example `reports/stuck-candidates-2026-12-01.html`. If a report with that name already exists, the new one gets a number, for example `stuck-candidates-2026-12-01 (2).html`. Double-click the file to open it in your web browser.

The tool prints a short summary when it finishes, for example:

```
Report written: reports/stuck-candidates-2026-12-01.html
Report date: 2026-12-01
47 rows read: 1 duplicate(s) removed, 44 applications.
Stuck: 18 (Dana Wu 13, Mike Torres 5)
Needs review: 16   On track: 6   Rejected: 4
```

**Try it with the sample file first.** This gives exactly the numbers above:

```
python3 -m stuck_report data/sample.csv --date 2026-12-01
```

(On Windows, use `py` instead of `python3`.)

### Options
- **`--date 2026-12-01`:** count days in status up to that date instead of today. Use it to redo an earlier week's report.
- **`--out FOLDER`** or **`--out FILE.html`:** save the report somewhere other than `reports`.

### If something goes wrong
- **The file can't be used:** the tool stops with a plain message saying why and which line, and says "No new report was generated." Any earlier report stays as it was.
- **Existing files are never replaced.** If a report with the same name already exists, the new one is saved alongside it as `… (2).html`, and the tool tells you. Delete old reports you no longer need.

## Using the report

### Summary
The cards at the top show how many applications are **Stuck**, **Need review**, **On track** and **Rejected**. The line below them confirms that every row of the export was accounted for. Click **see how** to see the breakdown.

### Messages for hiring managers
There is one message per manager. It lists only that manager's stuck candidates, longest-waiting first. Each candidate appears with their name and email, the status, how many days they've been in it, the limit, and a suggested next action.

1. Start a new email to the manager in your usual email program. The export doesn't include managers' email addresses, so add the recipient yourself.
2. Click **Copy subject** and paste it into the subject line.
3. Click **Copy message** and paste it into the body. The button turns green and says "Copied ✓".
4. Read it over and send.

If a button says "Copy failed", click inside the text box, select all (Cmd+A on Mac, Ctrl+A on Windows) and copy (Cmd+C or Ctrl+C).

The messages only describe what the export shows: how long each candidate has been in a status. The tool can't tell whether someone has already called the candidate.

### Needs review
These records couldn't be checked automatically. Fix them in Discovered. You don't have to wait a week: export again and rerun the tool straight away, and the fixed records will be checked. Open the new report from the "Report written:" line. Line numbers refer to the CSV file, where the header is line 1.

- **Over the limit, but not in any message** (amber box). These have already waited too long but couldn't go in a message, usually because the hiring manager is missing. Start with these. They are counted under Needs review only, not under Stuck.
- **Common issues** (purple box). Problems shared by several records, for example "No hiring manager on all 10 Electrician applications". One fix in Discovered may clear several items.
- **The list.** Click a row to see the problem, what to fix, and the record as exported. The buttons above the list filter it by problem.
  - **Conflicting records:** the same candidate and job appear more than once with different details. Decide which record is right and correct the other one. The tool doesn't pick one for you.
  - **Unrecognised status** (for example "Hired"): the status may well be correct. Check it in Discovered, then let us know whether the report should recognise it.
  - **Missing manager, date, email or job title:** add it in Discovered.

### Notes for you and file details
These are for your information and never appear in the messages:
- candidates who applied for more than one job;
- duplicate rows that were removed;
- columns the tool didn't use.

## Why a local HTML page
- **Your data stays on your computer.** The export contains candidates' personal details. Nothing is uploaded, and no account or API key is involved.
- **It opens in any web browser,** works offline, and needs no other software.
- **You stay in control of what's sent.** You read each message and send it from your own email. The tool never emails anyone.
- **Everything is on one page:** the messages, what needs fixing, and a check that every row was counted.

## Known limitations
- **It can only report on applicants in the export.** If the weekly export leaves out some applications, for example older ones that are still active, the tool can't see them, and anyone stuck among them will be missed. Check that the export includes every active application, not just recent ones.
- **The limits and suggested actions are our proposals** and still need your confirmation: more than 2 days in Assessment Completed, more than 3 in Interview Requested, and more than 7 in any other active status.
- **Statuses are matched against a fixed list.** Any other status goes to Needs review until the tool is told about it.
- **Dates written with slashes are read as US month/day,** for example 11/12/2026 is 12 November. Dates after the report date are treated as invalid.
- **The tool treats each row as the current state of an application,** not as one step in its history. Conflicting rows are never resolved automatically.
- **Assessment scores are not used.**
- **Saving can fail on some drives.** To protect existing files, the tool saves only where a report can be written safely in one step. On some network drives or USB sticks this isn't possible, and it stops with a message. Save the report to your computer's own disk instead.
- **Reports contain candidates' personal details.** Keep them as you would the export, and delete old ones when you no longer need them. Send managers the copied message, not the report file.
- **Testing so far is on macOS, with Python 3.12 and 3.13.** The Windows steps are standard but haven't yet been tested on a Windows computer. Python 3.10 and 3.11 haven't been tested.

## Running the tests (for whoever maintains the tool)
The tests need one extra package, pytest. The tool itself doesn't need it. From the tool's folder:

Mac:
```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
```

Windows:
```
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest
```

The tests include a generated 12,000-row file and a messy example export in `tests/fixtures/`. The agreed rules and acceptance criteria are in `DEFINITION_OF_DONE.md`.
