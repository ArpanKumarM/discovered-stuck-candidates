# Note: what next, and what can be reused

## What exists today
A tool that runs on the office manager's computer. She gives it the weekly export and gets one page back: a ready-to-copy email for each hiring manager listing their stuck candidates, plus a list of records to fix in Discovered. It has been tested on the sample, on messy files and on a 12,000-row file. The limits (2, 3 and 7 days) and suggested actions are our proposals. We have **not** measured how much of her two hours it saves.

## What we'd do next (proposed, not built)
1. **Try it with her first.** Sit in on one or two Mondays, time the whole job against today's two hours, see what she still checks by hand, and confirm the limits. Until then, any time saving is a guess.
2. **Read all active applications directly from Discovered.** The customer describes exporting "last week's applicants". We don't yet know whether that includes older applications that are still active. If it doesn't, those (the most likely to be stuck) are never checked. Reading directly settles the question either way.
3. **Limits set per customer**, because each company's process differs and ours are untested.
4. **A map of who owns each job, with managers' emails.** In the sample, all 10 Electrician applications had no manager. The export includes candidates' emails, but not managers'.
5. **Scheduled drafts that a person approves.** The drafts would be ready every Monday, and someone still checks them before they go out.

## What can be reused for the other 200 customers
Reading and checking the file, matching duplicate and conflicting records, applying the rules and building the report are not specific to this customer. What differs should be **settings, not separate versions**: status names and which ones are active, limits and suggested actions, date format, and who manages each job. Then a fix helps every customer, and a new customer needs settings, not code. Today these are written into the code, so moving them into a settings file is the first step.
