# Sharing a campaign

A campaign can be saved as **one `.html` file** that shows the campaign page exactly as it is in Command Center, frozen at the moment you
exported it. Your team opens it by double-click in Edge or Chrome. It needs no app, no sign-in and no internet, it can't change anything,
and it never reaches out to anything.

## Export

1. Open the campaign and click **Export**.
2. The panel shows what will go in (tasks, comments, attachments, pages, files) and roughly how big the file is.
   **Leave out Notes** drops the Notes tab and the Decisions log; the counts update.
3. Click **Export**. The file lands in your Downloads as `<campaign> – Snapshot – <date time>.html`.

Claude can do the same: `export_campaign_html(campaign_id, folder, include_notes)`. It doesn't need the app running and never overwrites
a file that is already there.

## What your team sees

The campaign page as you see it: Overview (calendar, key dates, workstreams and their leads), Tasks (table, board and timeline, with
filter, sort, group, hide and search), the comment drawer with links, pictures and PDFs, and Notes (pages and Decisions). "As of <time>"
is at the top, and every date ("13 days", "overdue", today's marker) is as of that moment.

They can look around, filter, open a task's comments, open a picture (it opens over the page; Esc closes it) or a PDF (a new tab, or a
download where a tab isn't allowed). They can't edit, add, delete or drop files in. The search box and Next action aren't in the file.

## What is never in the file

Other campaigns, your Notebook, tests, reports, wrap-up notes, your own Top 3, people who aren't on the campaign, anything in a Trash.
Whiteboards are left out. A link inside a campaign page to a Notebook page keeps its text, but the page itself isn't there. Everything
else the campaign page shows IS in the file (comments, revenue notes, Decisions, attached links and files): **use Leave out Notes, and
read the tasks, before you send it outside the team.**

## Limits

- The file can hold 25 MB of pictures and PDFs. One that doesn't fit stays in the list as a labelled row with nothing to open (the panel
  says so).
- With Pillow installed (`pip install --user pillow`, optional) large pictures (over 300 KB) are made smaller inside the file: longest
  side 1,600 px, a screenshot saved as a JPEG. The stored picture is never changed. Without Pillow the originals go in.
- The size in the panel is an upper bound; with Pillow the file can come out smaller.
- A file is a snapshot. To refresh it, export again.
- Tested in Edge. Chrome uses the same engine. Firefox and Safari haven't been tried.

## How it works (for whoever changes it next)

See "Campaign snapshot" and "The campaign file" in CLAUDE.md. In short: `db.campaign_snapshot` picks the data from a fixed list,
`app/snapshot.py` builds the file from `web/snapshot.html` (a template `build_web.py` makes from the mockup), `web/snapshot.js` stands in for the
server and allows only the listed controls, and `app/test_snapshot_page.py` + `app/test_snapshot_links.py` open a real file in headless
Edge and click through it.

## Later: publishing to Prism

Not built. Notes for when it is: Prism's `publish_artifact` takes the file as text, so Claude would have to carry the whole file through its
context, which can't work for a file with pictures. Publishing should be done by the app (it uploads the bytes itself), with Claude only
asking for it; a lean variant (no embedded pictures) is the only kind that should ever pass through Claude. Who can see a published file
needs deciding first, since it holds names, dates and comments.
