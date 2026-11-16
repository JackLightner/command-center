# Changelog

Every change to Command Center, newest first. The app reads this file for its Changelog page
(Admin menu, bottom left), so keep to the format:

    ## <version> — <YYYY-MM-DD> — <title>[ — milestone]
    One optional sentence that sums it up.
    ### Added | Changed | Fixed | Removed
    - one line per change, in plain words

A date starting with `~` is approximate. Versions: a new feature bumps the middle number, a fix bumps
the last one. A milestone is the first release of a new part of the app: a new place to go (its own page or
section, like Campaigns or the Notebook) or a new kind of thing you work with (like boards). Later improvements
to it are ordinary features, however big. Dates before 2026-10-20 come from the build chats and the database's pre-upgrade backups.

## 0.78.5 — 2026-11-16 — Double-click a cell for the text bar
### Added
- Double-click in a table cell, even an empty one, to bring up the text formatting bar. It goes away again when you start typing.

## 0.78.4 — 2026-11-16 — No formatting bar when you just click into a cell
### Changed
- Clicking into a table cell no longer pops up a formatting bar. Select some text and the text bar appears, with a table button at its end that opens the table tools (rows, columns, merge, split, highlight); selecting several cells still opens the table tools directly.

## 0.78.3 — 2026-11-16 — Text bar steps aside while you type in a table
### Fixed
- The text formatting bar no longer sits over your text while you type in a table cell. It goes away when you start typing and comes back when you click or select text.

## 0.78.2 — 2026-11-16 — Table tools stay out of the way while you type
### Fixed
- The table tools no longer stay on screen while you type in a table. Start typing and they go away; click in the table again, or press the table button on the text bar, to bring them back.

## 0.78.1 — 2026-11-16 — Text tools in table cells
### Changed
- Click into a table cell and the text formatting bar appears, the same one you get when you select text. A small table button at its end switches to the table tools (rows, columns, merge, split, highlight), and a text button there switches back. Selecting several cells still shows the table tools.
### Fixed
- Changing a block's type (Text, Heading, list...) no longer puts its alignment, indent or spacing back to the default.

## 0.78.0 — 2026-11-16 — Merge table cells
### Added
- Tables in your notes can now merge cells: drag across two or more cells and press Merge cells, or put the cursor in a merged cell and press Split cell. A button is greyed out when it wouldn't do anything.
### Changed
- Copy as Markdown keeps a table with merged cells lined up: the text sits in the first square and the squares it covers are blank.

## 0.77.0 — 2026-11-14 — Resize pictures from any edge or corner
### Changed
- A picture in your notes now has a handle on every edge and in every corner, so you can resize it by dragging up, down, sideways or diagonally. It always keeps its shape.
- The size label sits in the middle of the picture while you drag, clear of the handles.

## 0.76.0 — 2026-11-14 — Resize pictures in your notes
### Added
- Pictures in your pages can now be resized. Point at one and drag the bar on its left or right edge.
- While you drag, the picture clicks into place at a quarter, a third, half, two thirds, three quarters and full width, and at its original size. A small label shows the size. Hold Shift to drag freely.
- Double-click a bar to put the picture back to its original size. With a picture selected, [ and ] make it smaller or bigger one step at a time.
- A picture keeps its size as a share of the page width, so it looks the same with Full width or Small text on, in the page's PDF and in a shared campaign file. Ctrl+Z undoes a resize.

## 0.75.0 — 2026-11-14 — Add a task from Wrap up
### Added
- In Pre-Flight Checks, type in Find a task and choose "New task" to create a task that isn't on your list yet. It goes straight into the next empty slot on tomorrow's board, or to the top of the suggestions if all three slots are taken.
- You can type @GL2 or #seo to set its loop or channel, just as you do in Projects.

## 0.74.0 — 2026-11-13 — Table highlights match text highlights
### Changed
- Table cell and row highlights now use the same colours as text highlights: gray, brown, orange, yellow, green, blue, purple, pink and red. A cell highlighted yellow matches yellow-highlighted text exactly.
- Cells you already coloured keep their look as closely as possible: grey becomes gray, violet becomes purple, rose becomes pink and teal becomes green.

## 0.73.1 — 2026-11-13 — Table toolbar stays next to your row
### Fixed
- In a long table, the table toolbar now appears just above the row you're in (or just below it near the top of the window) instead of at the top of the table, where it could be off screen. The Highlight menu opens upward when there's no room below.
- Highlighted cells keep the same gridlines as the rest of the table.

## 0.73.0 — 2026-11-13 — Highlight table rows and cells
### Added
- Tables in your pages can now be coloured. Click in a table and use the new Highlight button on the table toolbar to colour this cell or this whole row: grey, yellow, green, teal, blue, violet or rose, or None to clear it.
- Select several cells first and the same menu colours just those cells, or every row they touch.
- Highlights stay with their cells when you add rows or columns, and they show in the page's PDF and in a shared campaign file.

## 0.72.0 — 2026-11-13 — Pick your own callout emoji
### Added
- Click the icon on any callout to change it. Choose from the emoji grid, type or paste any emoji, or go back to the callout type's own icon.
- A custom callout icon is kept in Copy as Markdown and in Claude's notes (`> [!NOTE] 🎯`), including joined emoji like 🧑‍💻.

## 0.71.2 — 2026-11-03 — Campaign Notes use the full width
### Fixed
- A campaign's Notes tab now fills the whole width of the page instead of stopping at a narrow column with empty space to the right. Decisions and the close-out note keep their reading width.

## 0.71.1 — 2026-11-03 — No Notebook pages flash in a campaign's Notes
### Fixed
- Opening a campaign's Notes no longer shows the main Notebook's pages for a second before the campaign's own pages appear (and the same going back to the Notebook).

## 0.71.0 — 2026-11-02 — Hide and move the menus on a board
Boards no longer have menus you can't get out of the way: hide any of them, move them, and bring them back from one small button.
### Added
- A small layout button on every board (drag it wherever you like). It lists each menu (Menu, Tools, Style, Code and Library, Zoom and undo, Help and the board bar above the canvas) with an eye to hide or show it.
- Hide all (Ctrl+.) clears the canvas completely, board bar included, and brings everything back exactly as it was.
- Move panels puts a grab area over each menu you can see: drag it anywhere on the board, or use the arrow keys (Shift for bigger steps). A menu can't be dragged off the board.
- Reset layout puts everything back where it started.
- The board remembers your layout in this browser, and new boards start the way you last left one. It is never saved into the board, so it can't cause an edit or a conflict.
### Changed
- If the window gets smaller, a moved menu is pulled back into view.

## 0.70.0 — 2026-11-02 — Edit your comments
Fix a comment after you've posted it, and see when it was changed.
### Added
- A pencil on every comment (in the comment drawer and in a campaign's Decisions) opens it for editing. Enter saves, Shift+Enter adds a line, Esc cancels.
- A comment you change more than 5 minutes after posting shows "edited" with the time. A quick fix inside 5 minutes stays unmarked, and once a comment is marked it stays marked.
- Claude can edit a comment too.
- Edits are recorded in your activity. Exported campaign files show the "edited" time but cannot edit.

## 0.69.0 — 2026-10-29 — Pictures open in a shared campaign file
The campaign file now lets your team look at a picture without leaving the page, and can make big screenshots smaller.
### Added
- In an exported campaign, click a picture (on a task or in a note) and it opens full size over the page. Esc closes it and leaves the comments open behind it. A PDF opens in a new tab, or downloads if the place showing the file doesn't allow tabs.
- If Pillow is installed on your computer (optional: `pip install --user pillow`), pictures over 300 KB are made smaller inside the file: no more than 1,600 pixels wide, and a screenshot saved as a JPEG. The stored picture is never touched.
### Changed
- The size in the Export panel now appears at once, even with many pictures. For a campaign with pictures it is an upper bound.

## 0.68.0 — 2026-10-29 — Share a campaign — milestone
Export a campaign as one file your team can open, and see what goes in before you send it.
### Added
- An Export button on every campaign. It shows what the file will hold (tasks, comments, attachments, pages, files) and how big it is, with one choice, Leave out Notes, which drops the Notes tab and the Decisions log and counts again.
- Export saves the file to your Downloads as "<campaign> – Snapshot – <date and time>.html". Open it by double-click, or send it. It shows the campaign as it was at that moment, and cannot change anything.
- Claude can export a campaign too, to any folder, and never over a file that is already there.
- Each export is recorded in your activity.

## 0.67.0 — 2026-10-29 — A campaign as a file
A campaign can now be built into one file that opens on any computer and works like the campaign page. There is no button for it yet.
### Added
- One file holds the whole campaign page as it was at that moment: the Overview with its calendar, key dates and workstreams, the Tasks board (table, board and timeline, with filtering, sorting, grouping and search), the comment drawer with its links, pictures and PDFs, and the Notes tab with its pages and Decisions. "As of" and the time sit at the top.
- It opens by double-click in Edge or Chrome, with no app and no internet, and it never reaches out to anything.
- Everything that would change something is switched off or taken away, so nobody can edit your campaign from the copy. The search box and Next action aren't in it.
- Pictures and PDFs are carried inside the file; one too large to fit shows as a labelled row with nothing to open.

## 0.66.0 — 2026-10-29 — A tidier Workstreams card
### Changed
- On a campaign's Overview, the Workstreams card now lines up: names on the left, each lead's initials in one column, and the count on the right as "16/24" with the finished number in bold.
- The progress bars are thinner, and a workstream with nothing finished yet is dimmed.
- Rename and remove still appear when you point at a row, but now float over the end of the name instead of pushing the columns around.
- A workstream's whole name, including "Project:", is one colour.

## 0.65.0 — 2026-10-29 — A campaign, gathered to share
The first piece of sharing a campaign with your team as one file. There is nothing to click yet; the export button comes next.
### Added
- The app can now gather everything a campaign's page shows, and nothing else, into one frozen copy: its tasks (without your own Top 3 marks), subtasks, comments, links and files, key dates, the people on it, its project, and its Notes pages and Decisions log.
- Nothing from other campaigns, your Notebook, tests, reports or wrap-up notes goes in, and whiteboards are left out. A copy can leave out the Notes tab altogether.

## 0.64.2 — 2026-10-29 — Workstream lead menu no longer cut off
### Fixed
- The menu for choosing a workstream's lead is no longer clipped by the edge of the Workstreams card, and it stays inside the window.

## 0.64.1 — 2026-10-29 — Workstream lead menu stays on screen
### Fixed
- The menu for choosing a workstream's lead no longer runs off the edge of the window; it moves back inside, or opens upward near the bottom.

## 0.64.0 — 2026-10-29 — A lead for each workstream
Say who to go to for each part of a campaign.
### Added
- Each workstream on a campaign's Overview can have a lead. Click the person icon beside it (it shows when you hover the row) to pick someone from your people list, or choose No lead. Their initials stay on the row.
- A lead follows a renamed workstream and goes away with a removed one. Someone who leads a workstream can't be deleted by accident: archive them, or delete them and their leads are cleared.
- Claude can set and clear leads too.

## 0.63.0 — 2026-10-29 — Pictures and PDFs on tasks
Show the finished work itself, not just a link to it.
### Added
- A task, subtask or test's comment drawer (now headed Attachments) takes pictures and PDFs: click the paperclip, drop files on the drawer, or paste a screenshot. A picture shows as a thumbnail that opens full size, a PDF opens in its own tab under its own name. Up to 10 MB each.
- Claude can attach a picture or PDF from your computer too, and a task's attachment list says which ones are files.
### Changed
- Clearing out unused files now counts files attached to tasks, so a screenshot is never removed while a task still shows it. Backups copy attached PDFs along with the pictures.

## 0.62.2 — 2026-10-29 — More event colors
### Added
- Key dates and events can be sky, mint, lime, sand, red, pink or indigo as well as the earlier colors.
### Changed
- Clicking an event or range on a campaign calendar scrolls back up to the Key dates card so you can change its color.
- A campaign's empty Notes tab no longer shows the explanation under its heading.

## 0.62.1 — 2026-10-29 — Honest line counts on the Changelog page
### Fixed
- The "lines added" figure beside each release no longer counts lines that only changed their line ending. Releases 0.60.0 to 0.62.0 showed thousands of lines for changes of a few hundred; they now show what was really written.

## 0.62.0 — 2026-10-29 — Notebook pages inside a campaign
Each campaign's Notes tab is now a full Notebook of its own: folders, pages and sub-pages with all the same formatting.
### Added
- The Notes tab on a campaign has the same page tree, editor, slash menu, images, tables, links, Trash and search as the Notebook, laid out the same way. Its pages belong to that campaign only and never appear in the Notebook, its search or its page lists.
- A campaign page can link to other pages in the same campaign and to Notebook pages (type [[ or @). A Notebook page can't link into a campaign, so those pages stay private to the campaign.
- Claude can read and write them too: notes and folders take a campaign, and there is a new call to read a campaign's whole tree.
- Deleting a campaign deletes its notes and folders.
### Changed
- The old plain text box on the Notes tab is gone (the Decisions log stays). Nothing is lost: any text it held is still in the database.

## 0.61.0 — 2026-10-29 — Colors for key dates
Key dates (like Phase 1 / Phase 2) can have a color so they stand out on the calendar.
### Added
- Pick a color when you add or edit a key date: blue, teal, green, violet, rose, yellow or grey (or the default white). The bar or chip and its text use it, the Key dates list shows a matching edge, and the main Calendar page shows the same color.
### Changed
- The hover card over a calendar task lists the owner, then the status, then the workstream, with no stray dots, and a finished task shows just a check and its date.

## 0.60.1 — 2026-10-29 — Easier to read calendar hovers and day panel
### Changed
- The hover card over a calendar task shows the owner's initials instead of their name, and the status with the same icon as the task pills.
- In the day panel each owner is now a larger heading with their count, with workstreams and tasks indented under it, and each task starts with its status icon.

## 0.60.0 — 2026-10-29 — A better campaign calendar
The calendar on a campaign's Overview now shows who owns what, handles busy days, spans date ranges and takes you to the work.
### Added
- Click "+N more" (or the day number) on a busy day to see everything on it, grouped by owner and then by workstream. A task with two owners is listed under each; tasks with no owner come last.
- Each task on the calendar shows its owner's initials, and its hover card names the owners.
- A key date can run over several days: add a last day when you add or edit it, and the calendar draws it as a bar across those days (continuing over the week's edge with an arrow). The Key dates list shows the range.
- Click a task on the calendar, in the day panel or one of the finished dots to open it on the campaign's Tasks board. It opens the workstream, scrolls to the row and highlights it, and clears a filter or Hide completed if one was hiding it. The address `#campaigns/<id>/tasks/<task>` does the same.
- Click a key date on the calendar to edit it.
### Fixed
- The date in the hover card over the Finished and Due bars was drawn as a bright block that was hard to read.

## 0.59.1 — 2026-10-28 — Icons in the Admin menu
### Changed
- Usage, Settings and Changelog in the Admin menu each have an icon beside them (a line graph, sliders and a stamp).

## 0.59.0 — 2026-10-28 — A beat when new numbers land
At A Glance now rewards fresh data with a short moment, without changing how the cards look.
### Added
- When new numbers arrive on Today's At A Glance cards, each number rolls up the last stretch to its value and the trend line draws in from the left, one card after another.
- A card that is up on its comparison gets one more beat: a thin ring from the end dot and the arrow settling into place. A card that is down gets the same roll and draw, without the ring.
- It plays only when the numbers themselves changed (opening the app, or a later refresh), not when you change the period, the comparison or the trend switch, and not with reduced motion on.

## 0.58.0 — 2026-10-28 — Back to Today after the liftoff
### Added
- A "Back to Today" button under the arrivals board once it has shown. It takes you to Today, and Enter works as soon as it fades in.
### Fixed
- The liftoff no longer stays on screen when you go somewhere else: clicking any page in the sidebar, or any other way of leaving Wrap up, closes it.

## 0.57.1 — 2026-10-28 — Wrap up without the Still open list
### Removed
- The "Still open" list on Taxi For Liftoff, where you could tick tasks you had finished. Finish a task where you work and it shows up on the departures board.

## 0.57.0 — 2026-10-28 — Settings, and rare liftoff endings — milestone
Admin now has a Settings page, and finishing the day sometimes ends with a surprise.
### Added
- Admin › Settings, with the chance of each rare liftoff ending: a missile, a kaiju or a UFO abduction, 3% each to start. The normal takeoff gets what is left, 0 turns an ending off, and Preview plays any of them.
- Three rare endings for the liftoff after you finish the day. A missile pops the plane, a giant hand catches it and feeds it to a kaiju, or a flying saucer beams it up. The day is saved first, the board still lists your top 3 with their own statuses, and the heading says your day is still saved.
### Changed
- A rare ending never comes twice in a row, and reduced motion always gets the normal takeoff.

## 0.56.0 — 2026-10-28 — Wrap up in two steps, then liftoff
Wrap up is now Pre-Flight Checks (pick tomorrow's top 3) and Taxi For Liftoff (what got done, a note), and finishing the day sends a plane off.
### Added
- A step bar at the top of Wrap up: Pre-Flight Checks, Taxi For Liftoff, Liftoff. Its lines fill as you pick your three and as the day's tasks come in, and each step gets a check.
- Finishing the day plays a short liftoff the first time: your note is printed, a plane takes off, fireworks go up, and a Monday Arrivals board lists your top 3 with each task's own status (Planned, In progress, Review, Engineering review).
- The day's finished tasks now show on a departures board with the time, project and how long you focused (hh:mm:ss), under "N tasks departing".
- The task list under the search box now has page arrows, five tasks at a time, with Campaigns always first. It also works on Today's "Choose your top 3".
### Changed
- Your top 3 for the next day is a three-slot board; the search box lists suggestions without filling anything for you. The "Use the suggestions" button on Wrap up is gone.
- Next only needs a pick when there are tasks to pick from, so you can always end your day.
- Opening Wrap up after the day is finished goes straight to Taxi For Liftoff with Save changes, and the liftoff does not play again.

## 0.55.2 — 2026-10-28 — Two years of Klaviyo history
### Changed
- A first Klaviyo pull now goes back two years, so changes against the same weekdays last year work for every period. To extend an existing pull, run `python app/klaviyo.py pull --backfill`.

## 0.55.1 — 2026-10-28 — Clearer Klaviyo key errors
### Fixed
- A Klaviyo key that isn't recognized is now told apart from one without the right permissions, and Klaviyo errors name the call that failed.
- The Klaviyo requests now identify themselves as Command Center, and the key check no longer needs account access.
- Daily campaign and flow revenue now come from Klaviyo's revenue-by-day data, because Klaviyo's reports have no daily campaign view. A first pull is also faster.

## 0.55.0 — 2026-10-28 — Klaviyo on Reporting and Today
Reporting › Klaviyo and the Lifecycle channel on Today now show real Klaviyo revenue once the daily pull has run.
### Changed
- Klaviyo revenue, flow revenue and campaign revenue use the real numbers for every period and comparison, with the real weekly trend and the chosen period's chart on Today.
- The Flows and Campaigns tables show the real last 30 days. Flow conversion rate and campaign click rate are still sample data, and the page says so.

## 0.54.0 — 2026-10-28 — Klaviyo revenue, pulled daily
Campaign and flow revenue now come straight from Klaviyo once a day, with no routine or export needed.
### Added
- The app asks Klaviyo for each day's campaign revenue and flow revenue (a year of history the first time) after 6 am, once a day. If the laptop was off it catches up when you open the app, and it retries every hour after a failure.
- The Flows and Campaigns tables on Reporting › Klaviyo are filled from Klaviyo's last 30 days (recipients, open and click rates, revenue, and each flow's change against the 30 days before).
- A late or failed Klaviyo pull is recorded in the feed status like the other feeds, and Claude can read it. Nothing happens until you set the key.
- A "Klaviyo revenue" total (flows plus campaigns) alongside the flow and campaign figures.
- `python app/klaviyo.py check` tests the key; `python app/klaviyo.py pull` pulls right now.

## 0.53.4 — 2026-10-27 — Top 3 picker column names
### Fixed
- Revenue, Due and Priority in the Top 3 picker now sit on the same line as the first group's name (Campaigns),
  right above the columns they describe, instead of floating above the list.

## 0.53.3 — 2026-10-27 — Easier to scan Top 3 picker
### Changed
- The Top 3 picker has a larger serif heading, serif channel names with more room above them, and slightly larger, heavier
  task titles, due dates and revenue dots, so the list is quicker to scan. Your slots use larger titles too.

### Removed
- The "Up to three, in the order you want to tackle them" line under the picker's heading.

## 0.53.2 — 2026-10-27 — Campaigns first in the Top 3 picker
### Changed
- In the Top 3 picker the Campaigns group is always at the top of the list, then groups that include Campaigns, then the rest.

## 0.53.1 — 2026-10-27 — Due dates in the Top 3 picker
### Fixed
- The Top 3 picker shows due dates as mm/dd/yyyy, like the task boards, centered in their column.

## 0.53.0 — 2026-10-27 — Top 3 picker, split desk
### Changed
- Choosing your Top 3 now has your three on the right and the tasks to pick from on the left, grouped by channel.
  Slot 1 is the biggest, and the next empty slot is brighter.
- Every task shows its due date (Overdue and Today in orange) and priority as three bars, in the list and in your slots.
- A task you add leaves the list on the left and appears in your slots; removing it puts it back.
- On the narrower Wrap-up screen the slots sit above the list.

## 0.52.4 — 2026-10-27 — Cleaner task renaming
### Fixed
- While you rename a task on a project board, the play, log time and trash buttons no longer appear on that row.

## 0.52.3 — 2026-10-27 — Clearer bar hover on Campaigns
### Fixed
- Hovering a bar in a campaign's At A Glance now lights up its whole column, so days with no tasks are easy to point at,
  and the hover label's text can no longer be accidentally highlighted.

## 0.52.2 — 2026-10-27 — Search clicks counted properly
### Fixed
- Clicking a Ctrl K search result with the mouse is now counted as opening it; before, only pressing Enter was, so
  Usage showed those searches as "nothing opened".
- The record of each search now also keeps which result you opened, not just its kind.

## 0.52.1 — 2026-10-27 — Even bricks on the Growth Update
### Fixed
- The project towers on the Growth Update draw every brick the same height with even gaps; on scaled displays some
  looked thicker than others, and the empty "to do" bricks looked uneven.

## 0.52.0 — 2026-10-27 — Log time by hand, and see what a release changed
Add time you spent without the timer, and compare how you worked before and after any release.
### Added
- A clock button sits beside the play button when you hover a task on Projects or a campaign board. It opens a small
  form: pick 15, 30, 45, 60 or 90 minutes (or type any amount up to 12 hours) and when you finished, then Log.
- Logged time counts as focus time on the Usage page and shows as "Logged by hand" under timer habits, which
  otherwise only look at timed sessions.
- Usage has a "Before and after a release" section: pick a release and see, per day, your focus time, sessions,
  time in the app, tasks, edits, due dates moved, searches, board changes and Undo for the two weeks before against
  the days since, plus your most used pages and buttons. Better moves show in green and worse ones in red.
- Dots above the twelve-week focus chart mark the weeks with releases; click one to compare that week's newest release.
- A dash means that figure wasn't recorded yet before the release, and other releases in the same days are listed.
- Claude can log time with log_time and run the same comparison with get_release_impact.
### Fixed
- Try again on the Usage page now retries when the first load fails.

## 0.51.0 — 2026-10-27 — Usage — milestone
A new Usage page under Admin shows where your week went: your focus time, your work and how you use the app.
### Added
- Admin › Usage, one week at a time (Monday to Sunday), with arrows to step back through earlier weeks.
- Five numbers at the top: focused time, focus sessions, how much of your focus went to revenue-linked work, tasks
  finished and time in the app, each against the week before.
- Focus: twelve weeks of focused time, a weekday by hour map of when you focus, your top tasks, timer habits (planned
  against actual time, time added, pauses, how sessions ended) and your time by loop, channel and project.
- Work: tasks created and finished, edits and the fields you change most, due dates moved and the tasks slipping
  most, and how much was done by you and how much by Claude.
- The app: time on each page, Ctrl K searches and the ones where you opened nothing, board changes, Undo and the
  buttons you use most.
- Claude can read the same week with get_usage_report.
### Changed
- The Admin menu now opens Usage first; the Changelog is still one click away.

## 0.50.0 — 2026-10-27 — A record of how you use the app
The app now notes which pages you use, for how long, and which tools, without changing anything you see.
### Added
- How long each page is on screen, counted only while the window is in front and you've used it in the last 10 minutes.
- Board changes on Projects and campaign boards: switching between table, board and Gantt, sorting, grouping,
  filters, Hide completed and the board's search.
- Each Ctrl K search: what you typed, whether you opened a result and what kind (task, test, note, page), so
  searches that find nothing show up.
- Opening a comment drawer or a field on a board, and pressing Undo.
- The notebook's page menu, formatting toolbar and slash commands, the Growth Update's buttons, code cards and Admin.
- Claude can read it all with get_ui_events.

## 0.49.0 — 2026-10-27 — A fuller record of what you do
The app now keeps a record of nearly everything you change, ready for the Usage page.
### Added
- Edits to tasks, subtasks, tests, campaigns and calendar items are recorded with what changed, from what to what.
  A quick run of edits to the same thing counts as one, and a change you undo straight away isn't kept.
- Moving a task's due date is recorded on its own, with how many days it moved, so tasks that keep slipping show up.
- New, renamed and deleted projects are recorded, and so is reordering projects, tasks and subtasks or dragging a
  task into another project.
- Deleted comments, workstream renames and calendar items added, changed or removed are recorded too.
- Long text such as notes and test write-ups is recorded only as its length, never the words.

## 0.48.0 — 2026-10-27 — Focus on any task
Start the focus timer from any task, and every session is now kept as it happens.
### Added
- Hover over a task on the Projects board (table or cards, campaign boards too) and a play button appears beside
  Delete. It opens the timer on that task straight away, with no choosing or spinning, and leaves your Top 3 alone.
- Starting a task while another session is running ends that one and switches to the new task.
- Each session is recorded the moment the timer starts, along with everything you do on the clock: pausing, resuming,
  adding or changing time, time's up, keep going, stepping away and coming back, and how it ended.
- A session keeps the task's loop, channels, project, campaign, priority and revenue link as they were when you
  started, so re-tagging a task later never changes your past weeks.
- If the app goes quiet for two hours in the middle of a session (laptop closed), that session is closed as
  abandoned at the last moment it was seen. Coming back starts a fresh session on the same task.
- Claude can read your sessions with get_focus_sessions.
### Changed
- Your earlier focus sessions are copied into the new record, so nothing from before is lost.

## 0.47.0 — 2026-10-27 — Command Center branding on notebook PDFs
A notebook page's PDF now starts with a Command Center strip, and you choose whether it appears.
### Added
- Exported PDFs carry the Command Center mark and name at the top, with the day the page was last edited on the right.
- A "Command Center branding" switch in the page menu (…) turns the strip on or off. It stays as you leave it, for the
  app and for Claude's exports alike. Without the strip the PDF is exactly as before.
- Claude's export_note_pdf follows that switch, and can override it for a single file.

## 0.46.0 — 2026-10-27 — Save a notebook page as a PDF
Share a page in Teams exactly as it looks in the app.
### Added
- Page menu (…) on a notebook page now has Export as PDF. It saves the page to your Downloads in the same dark theme,
  as one tall page, with its font, text size, width, tables, callouts and images as you see them.
- Embedded videos and other players show as a link card in the PDF, and links to other pages show as plain text.
- Claude can make the same PDF with export_note_pdf. Boards can't be exported yet.

## 0.45.0 — 2026-10-27 — Choose your next action, or be surprised
Next action now asks how you want to start.
### Added
- Clicking Next action shows your open Top 3 to pick from (Enter starts the first one, 1 to 3 start that one) and a
  Surprise me button (S) that spins the wheel as before.
### Changed
- Skip brings you back to the same choice, without the task you skipped.
- Shift+click is no longer needed to pick a task yourself.
### Fixed
- Sessions longer than an hour no longer crowd the ring: the clock digits get smaller past 1:00:00.

## 0.44.0 — 2026-10-27 — Each campaign has its own project
A campaign's tasks now live in two places at once: on the campaign's Tasks tab and in its project on Projects.
### Added
- Every campaign is linked to a project. A new campaign gets one named after it; Black Friday / Cyber Monday is
  linked to BF/CM Campaign, where most of its tasks already were.
- A Project field in a campaign's Details, to file its tasks under another project. Its tasks move with it.
- On Projects, a campaign's project shows the campaign's name next to it. Click it to open the campaign's tasks.
### Changed
- A task added on a campaign's Tasks tab goes into the campaign's project instead of Unsorted. Campaign tasks that
  were sitting in Unsorted have been moved there.
- A task added in a campaign's own project on Projects joins the campaign (under No workstream). A project shared
  with other work, like Email, doesn't pull tasks into a campaign.
- Renaming a campaign renames its project too while the project still has the campaign's name.
- The calendar no longer shows a campaign's project as a second bar beside the campaign.

## 0.43.0 — 2026-10-27 — Command Center gets its own window and taskbar icon
Install it from Chrome once and it opens like a program: its own window, no tabs, its own orange C on the taskbar.
### Added
- Command Center can be installed as an app from Chrome's address bar. It opens in its own window, and clicking the
  icon again brings back the open window instead of a second copy.
- The Command Center shortcut opens that window, starting the dashboard first if it isn't running. Once it's pinned,
  the pinned icon and the open window are one taskbar button.
### Changed
- The window and taskbar now say "Command Center".

## 0.42.0 — 2026-10-25 — A Campaigns overview laid out like Today
One page that shows how a campaign is going, what's moving and what's coming, with a calendar of the whole campaign.
### Added
- A calendar of the campaign's weeks: key dates, open tasks on the day they're due and a dot for each task on the day it
  was finished. Point at anything to see what it is. The arrows move it four weeks at a time.
- Add key dates from the Key dates card on the right, and edit or remove them there.
- At A Glance: task completion, tasks finished in the last 14 days and tasks due in the next 7, each with a small chart like Today's.
### Changed
- Overview, Tasks and Notes sit on their own row under the campaign menu.
- Key dates, workstreams and what's in progress are cards down the right, like on Today.
- Orange is kept for the buttons and for a task due tomorrow or sooner.
- The objective moved into Details.
### Removed
- The Needs a look list and the old timeline. The calendar takes the timeline's place.

## 0.41.2 — 2026-10-25 — A quieter warning on Today's numbers
### Changed
- When a number's data didn't arrive or is out of date, a small warning mark now sits beside its name instead of a line of text under it. Hover the mark to see what went wrong.

## 0.41.1 — 2026-10-25 — A calmer top of the Growth Update
### Changed
- Export PDF is the only button beside the title now. The week sits on the line under it, next to your name, the way
  it reads on the PDF.
- When each week's report closes moved to the bottom of the week list: open the week and choose Change.

## 0.41.0 — 2026-10-25 — Export the Growth Update as a PDF
### Added
- Export PDF on the Growth Update saves the week as one tall PDF page that looks just like the page, ready to send to
  Chad or open in your 1-on-1. If it can't be made in one click, your browser's print window opens instead, where you
  can save it as a PDF.
- The clock button next to the week picker sets when each week's report closes (Friday 8:00 am unless you change it).
### Changed
- The reminders on Today and Wrap up now say your Growth Update is ready, and stop once you've exported it.
### Removed
- The email to Chad: Email to Chad, Copy, Create Outlook draft and Regenerate are gone. Earlier weeks stay on the page.

## 0.40.0 — 2026-10-25 — Today suggests your Top 3
### Added
- Empty Top 3 slots on Today now show the best next tasks (overdue, due soon, high priority, already in progress, tied to
  revenue) with why each was picked. Add takes one, Add all fills the Top 3, and Skip swaps in the next one for the rest
  of the day.

## 0.39.0 — 2026-10-25 — The Weekly update becomes the Growth Update
The page you show Chad in your 1-on-1: the week's numbers, what you'd talk about, what moved and what's next.
### Added
- Key numbers at the top in the same cards as Today: the last 7 days against the 7 before, with a small line for each.
- Growth Headlines and a Next Week Plan you can write and format like a notebook page. Until you edit them they fill
  themselves in: the biggest talking points of the week, and everything due in the next 7 days by project.
- Projects as towers, one brick per task, with this week's work stacked on top. Choose which projects show.
- Tests with the same progress bars as Today's Live tests, and everything you finished, day by day, beside the page.
- A week picker to look back at earlier weeks, and your name under the title.
- An Organic key events number, ready for when that data starts coming in.
### Changed
- The email to Chad is still there: Email to Chad shows it, with Copy, Create Outlook draft and the schedule as before.

## 0.38.0 — 2026-10-23 — Test tabs that read as questions
Each tab on a test's page now asks the question its fields answer, with the answer beside it.
### Changed
- Design asks What changes?, Who sees it? and How many do we need? The control and each variant sit side by side as before and after, and the split is a small chip under the audience.
- Results asks What's happening?, How should we read it? and What do we do next? A closed test asks What happened? and What did we learn?
- Evidence asks Why do we think it'll work? and What did we see?, with each source's name above what it showed.
- The log groups its entries by week of the test.
- On a narrow screen each question sits above its answer.

## 0.37.1 — 2026-10-23 — Claude no longer stalls reading the changelog
### Fixed
- Asking Claude for the changelog could freeze its connection to the dashboard until restarted. It now answers right away.

## 0.37.0 — 2026-10-23 — Calendar views from a day to a year
The calendar opens on this month, and the same timeline zooms from a week out to a whole year.
### Added
- The range menu offers Today, This week, This month, 6 months and This year. Picking one shows the current period; the arrows move a day, week, month, 6 months or year at a time.
- Today is a list of the day's events, tasks due, running tests and active projects.
- This week has a column per day and shows tasks due as well as tests, projects and events.
- This month has a column per day, with the weeks marked.
- 6 months and This year use slimmer rows and show events as markers (hover for the name). The year also shows its quarters.
### Changed
- The calendar opens on the current month instead of 8 weeks.
- The calendar's lines are evenly drawn: 6 months shows one line per month instead of mixing week and month lines.
- On a phone-sized screen the month is a list by day.
### Removed
- The Today button. Picking a view takes you back to the current period.

## 0.36.0 — 2026-10-22 — Changelog you can fold and search
### Added
- A year of releases at the top of the Changelog, one square per day like GitHub's contribution grid. Click a day to see just its releases.
- Search the changelog: matches are highlighted, and only the changes that match are shown.
- Show All, Milestones, Features or Fixes.
- Each release is one line until you click it; each day folds, and one button opens or closes everything.
- Each release shows how many lines of code it added.
### Removed
- The "Running now" panel. The version you're running sits next to the page title.

## 0.35.1 — 2026-10-22 — Smaller hypothesis text
### Fixed
- A test's hypothesis is set smaller, about 60% of its old size, so it no longer competes with the test's name.

## 0.35.0 — 2026-10-22 — A test page built around the hypothesis
Each test now opens on what you're betting and what it's worth, with a calmer timeline and the details in tabs.
### Changed
- The hypothesis is the biggest thing on a test's page, in one panel with what it's worth: click a bar to set Small, Medium or Large, and add the estimate and how it moves revenue.
- When a test is closed, the result and the decision sit at the bottom of that panel, and the panel's border turns green for Won, red for Lost and grey for Inconclusive.
- The timeline is a day-by-day ruler with a large count beside it (days left, days to start, or days run). Click the count to change the dates.
- Log entries show as small markers on the timeline; hover one to read it.
- Variants and setup, results, evidence and the log are now tabs. A closed test opens on Results.
- Start test, Close test and Reopen test are quiet links at the bottom of the page, next to Hold to delete.
### Removed
- The guardrail metric no longer shows on the test page.

## 0.34.2 — 2026-10-22 — Channels chart follows the date range
### Fixed
- The chart in Today's Channels block now covers the period you pick, like the At A Glance cards: a point per day up to a month, then weeks, then months, with dates to match. It used to always show the same 12 weeks.
- When there's nothing to compare with, the change shows just a dash, without an up arrow.

## 0.34.1 — 2026-10-22 — AI traffic no longer counts ChatGPT ads
### Fixed
- AI referral sessions and their key events no longer include paid ChatGPT ad clicks (Aug 4 – Sep 19), which made AI traffic look down 57%. It is down about 6%, in line with GA4's AI Assistant channel.
- The past year of AI traffic was re-pulled with the new rule so every comparison uses the same definition. Grok is now counted too.
- A change is no longer shown against a period the data only partly covers. AI traffic starts Oct 13, 2025, so its change vs last year shows a dash until a full year exists.

## 0.34.0 — 2026-10-22 — AI Search on Today shows real GA4 traffic
### Changed
- The AI Search view of the Channels block on Today now shows your real AI referral sessions from GA4, with the change vs last year or the previous period, for whichever dates you pick.
- Its 12-week chart is the real weekly line. Last year's line starts in mid-October 2025, when the GA4 data begins, instead of dropping to zero before that.

## 0.33.1 — 2026-10-22 — Folded sidebar keeps its icons in place
### Fixed
- Folding the sidebar no longer pushes the icons down: every icon stays at the same height as when it's open.
- The fold button no longer sits under the logo in the folded sidebar. Hover the logo to get it back in the same spot.

## 0.33.0 — 2026-10-22 — Month to date in At A Glance
### Added
- "Month to date" in the At A Glance date menu, between Last 90 days and This year: the 1st of the month through yesterday.
- Previous period compares the same days of last month (Oct 1–21 vs Sep 1–21; a shorter month stops at its last day).
- Last year compares the same dates a year ago (Oct 1–21, 2025), and the menu says "same dates" while Month to date is picked.
- Trial to paid shows the month to date of trials that have had 30 days to pay (on Oct 22: Sep 1–21).
- The Organic search tab in Reporting gets Month to date too.

## 0.32.0 — 2026-10-22 — Boards show images in true colour
Pictures on a board now look exactly like the original, and each board can be dark or white paper.
### Changed
- Boards no longer wash out images: whites stay white, blacks stay black and colours keep their punch.
- New boards start on the app's warm dark background, with the toolbar and menus in the app's colours.
### Added
- White paper / Dark paper in a board's menu switches that board's paper; the pen colour switches with it.

## 0.31.0 — 2026-10-22 — Focus mode: spin for your next action
Next action now picks one of your Top 3 for you and gives you a clock to focus on it.
### Added
- Next action dims the page and spins a wheel made of your open Top 3. Where it stops is what you work on; the
  winning slice becomes the clock. Click or press Space to stop the wheel at once. Shift+click Next action to pick yourself.
- Set the clock to 15, 25, 45 or 60 minutes, click the digits and type any length, or use −5 / +5 and the arrow keys.
  The next session starts at the length you used last.
- Pause, Skip (spins again across the rest), Spin again (once, in the first 15 seconds) and Done, which finishes the
  task with sparks on its Top 3 row.
- When time runs out the ring pulses and you choose: Done, 5 more minutes, or keep going (it counts the extra time).
- Esc steps away to a bar at the bottom with the clock still running; click it to come back. The browser tab shows
  the time left. A reload picks the session up where it was.
- Optional sound (off to start): a tick as the wheel turns, a chime when time's up.
- Every focus session is kept in the activity record (time on the clock, done / skipped / stopped, spun or picked).
### Changed
- Time spent in a running focus session counts as using the app, even with your hands off the keyboard.
### Fixed
- The highlight on the Top 3 task you're focusing on no longer disappears when the page refreshes its data.
### Removed
- The old fixed 25-minute bar at the bottom of the page.

## 0.30.2 — 2026-10-22 — No tips under the board toolbar
### Removed
- The line of tips under a board's toolbar ("To move canvas, hold mouse wheel…" and the others) is gone.

## 0.30.1 — 2026-10-22 — Font size menu stays open
### Fixed
- The font size menu on a board closed as soon as you let go of the click, so no size could be picked. It now stays
  open until you choose, and works while you're typing in a box: the size changes and you keep typing.

## 0.30.0 — 2026-10-22 — Exact font sizes on boards
### Changed
- Font size on a board is a menu of numbers (10 to 128) instead of S, M, L and XL. Text inside a shape re-wraps and
  stays centred, and the shape grows to fit it; with nothing selected, the menu sets the size of the next text you type.

## 0.29.2 — 2026-10-22 — Cleaner board toolbar
### Changed
- The board toolbar no longer shows a number beside each tool. The number keys still pick tools.

## 0.29.1 — 2026-10-22 — Board title shown once
### Fixed
- A board's name no longer appears twice. The top bar shows the folder it's in, then the board's icon and name, which
  you edit right there, and the board starts directly below it.

## 0.29.0 — 2026-10-22 — Collapsible menus
More room for boards and wide pages: both side menus can be tucked away.
### Added
- A button beside the Command Center name shrinks the sidebar to a slim strip of icons. Hover the strip and the full
  sidebar slides over the page; move away and it tucks back.
- In the Notebook, a button at the top of the Pages list hides it, and a button at the left of the page bar brings it
  back. Move the mouse to the left edge of the page and the list slides over, so you can still jump to another page.
- Ctrl + \ hides or shows both menus at once.
- Boards open with the Pages list hidden, so the whole screen is the canvas; regular pages keep it open. Each menu
  remembers how you left it.

## 0.28.0 — 2026-10-22 — From board to production
Code cards leave the board as real pages, Claude can build them from your sketches, and boards attach to tasks.
### Added
- A code card's editor can copy the page's HTML or download it as an .html file, ready to hand to production.
- Claude can add code cards, read their code and change it. Ask it to turn a sketched frame into a page and the card
  lands next to the frame; if you changed the board in the meantime, nothing of yours is overwritten.
- "Attach to a task…" on a board or page (its menu) and on a code card (its editor) links it to an open task or a
  campaign. The link shows in the task's Links and opens the board, or the card with its code open.
### Changed
- Clicking a card's small link icon opens its code instead of a dead web address.

## 0.27.0 — 2026-10-22 — Live code cards on boards
Drop real HTML, CSS and JavaScript onto a board and see it running as it would on a page.
### Added
- "Code" on a board adds a card that runs its own HTML, CSS and JavaScript: scripts, animations, forms and libraries
  loaded from the web all work. Pasting HTML onto a board makes a card from it, whole pages included.
- "Edit code" on a selected card opens an editor beside the board with HTML, CSS and JS tabs and colour-coded code; the
  card updates a moment after you stop typing, and the board moves so the card stays in view.
- Each card lays its page out at Desktop (1440), Tablet (768), Mobile (390) or any width you type, scaled to fit the
  card, so you can put the same design at three sizes side by side.
- Script errors show on the card and in the editor, with the line of your JavaScript they came from.
- Click a selected card to use it like a real page (buttons, forms, scrolling); Esc or a click outside goes back to
  arranging the board.
### Changed
- Cards are locked away from the dashboard: their code can't read or change your data, and the server refuses any
  request that comes from a card or another website.

## 0.26.0 — 2026-10-22 — Boards — milestone
A Notebook page can now be a whiteboard, for sketching flows and pinning up images.
### Added
- "New board" in the Notebook (and "New board here" on a folder): shapes, arrows that stay attached, sticky text,
  frames, freehand drawing, and images you paste or drop. Boards live in the page tree like any page: favorites,
  Move to…, Duplicate, Trash, and Ctrl K finds them and the words on them.
- Miro-style controls: the mouse wheel zooms toward the pointer, holding the wheel button (or Space) and dragging moves
  around, and a trackpad scrolls and pinches as usual. Each board remembers where you were looking.
- Boards save as you go, like pages. If Claude changes a board while you have it open, the new version slides in
  without moving your view; if you both changed it, you choose which to keep.
- Claude can make boards and read them as an outline: what's in each frame, the text, the images, and the arrows
  between things ("Landing page" → "Start trial").
- A shape can link to a Notebook page; that page then lists the board under "Linked from".

## 0.25.3 — 2026-10-22 — Data source on metric pages
### Changed
- Free trials, trial to paid and sales each show their data source (Power BI report) instead of a paragraph.
- The Campaigns card on Today no longer shows "10 of 21 tasks"; it keeps the percentage and days left.

## 0.25.2 — 2026-10-22 — Cleaner comment drawer
### Changed
- The comment drawer header shows just the task name; the "Links and comments" caption is gone.

## 0.25.1 — 2026-10-22 — "Nurse Mike" counts as brand
### Changed
- Brand vs non-brand counts searches for "nurse mike" as brand, alongside Simple Nursing.

## 0.25.0 — 2026-10-22 — Organic search is real
Reporting's Organic search tab shows Search Console's numbers instead of sample data.
### Added
- Organic search tab: real clicks, impressions and click-through rate for the chosen period, compared with last year
  (or the previous period), and the real 12-week line.
- Top queries, Top pages and Brand vs non-brand from Search Console: the last 30 finished days, with the change
  against the same days last year. The morning pull refreshes them every day.
- The Organic view of Today's Channels block uses the same real numbers.
### Changed
- Impressions in the millions show as "15.3M".
- "Sample data" labels stay only on what is still sample (Klaviyo, the AI Search and Lifecycle views on Today).

## 0.24.2 — 2026-10-21 — Date button shows just the dates
### Changed
- The date button on At A Glance and Channels reads only the date range again; the comparison shows in the menu and as the dotted line.

## 0.24.1 — 2026-10-21 — Comparison moves into the date menu
### Fixed
- Choosing what to compare against works again: the separate "vs Last year" menu opened off the edge of the screen.
### Changed
- The comparison (last year or the previous period) is now picked at the bottom of the date menu, and the date button shows both, e.g. "Last 30 days · vs last year".
### Removed
- "Last year, by semester week": semester dates differ from school to school, so it only ever repeated "Last year".

## 0.24.0 — 2026-10-21 — At A Glance as a trend line
### Added
- A switch beside the date range on At A Glance turns the bars under each card into a trend line, with the comparison period (last year or the previous period) as a dotted line behind it. It remembers your choice.
- Hovering a point on the line shows that day's number and the comparison's number for the same days.

## 0.23.0 — 2026-10-21 — Sales, search and AI traffic arrive on their own
The morning pull now fills in Sales, Search Console and AI traffic along with free trials, so Today's numbers are never quietly days old.
### Added
- Sales, organic search clicks and impressions, and AI assistant traffic (sessions and the two key events) now load every morning at sign-in, with free trials.
- Sales history back to December 2024 and Search Console back to June 2025, so last-year comparisons work for Sales.
- The Sales card warns when its numbers are stale or the morning pull failed, like the trial cards.
### Fixed
- Sales stopped at Oct 11, so its last 30 days covered an older month than the other cards.

## 0.22.1 — 2026-10-21 — Campaign name in Today's Top 3 no longer cut off
### Fixed
- In Today's Top 3, a task's campaign now shows in full as a small line under the title (with a dot in the accent colour) instead of a clipped tag pushed to the right.

## 0.22.0 — 2026-10-21 — One click to open, ready at sign-in
Command Center has its own icon in the Start menu and on the desktop, and the server is already running when you sign in.
### Added
- A Command Center shortcut in the Start menu and on the desktop (with the app's icon) that opens the dashboard; you can pin it to the taskbar.
- The server starts by itself, with no window, when you sign in to Windows, so the page opens straight away.
### Changed
- Starting the dashboard from scratch takes a few seconds instead of 10 or more: it skips the slow checks it used to run every time
  and only installs missing pieces if the server can't start.
- If the server can't start, a message box says so and points to the log, instead of a window that stays open.

## 0.21.2 — 2026-10-21 — Even bars from the first load
### Fixed
- The bars under each number are the same width as soon as the page opens, not only after you change the period;
  this also covers opening the app on another page and then going to Today.

## 0.21.1 — 2026-10-21 — Crisp bars on At A Glance
### Fixed
- The bars under each number are drawn the same width on screen; on scaled displays some looked thicker or
  fainter because each one was nudged by a fraction of a pixel.

## 0.21.0 — 2026-10-21 — Trials update when you sign in
### Changed
- The free-trial numbers now refresh on their own a few minutes after you sign in each morning (once a day), from
  this PC, instead of waiting on a cloud job that needs company approval for GitHub.

## 0.20.5 — 2026-10-21 — No notes on the Weekly update
### Removed
- The two notes on the Weekly update page ("This only makes a draft…" and "Edits save automatically…").

## 0.20.4 — 2026-10-21 — One "nothing is sent" note
### Removed
- The schedule line under Weekly update no longer repeats "Nothing is sent until you send it"; the note beside
  the draft already says so.

## 0.20.3 — 2026-10-21 — Shorter Covers line
### Changed
- On the Weekly update, the Covers line just says "edited" once you've changed the draft.

## 0.20.2 — 2026-10-21 — Bars line up on At A Glance
### Fixed
- The bars under each number start right under it and end at the card's edge again, instead of starting
  indented; they stay even at any window size and display scaling.

## 0.20.1 — 2026-10-21 — Even bars on At A Glance
### Fixed
- The daily bars under each number (Last 28 and 30 days) are all the same width with even gaps, instead of a
  mix of thicker and thinner bars.

## 0.20.0 — 2026-10-21 — Weekly update on a schedule
Chad's update builds itself on the day and time you pick, and Today tells you when it's ready to send.
### Added
- Pick when the weekly update builds itself (Change, under the Weekly update title). It starts on Friday at 8:00 am.
- At that time the draft is built from everything since the last update, so changing the day never skips or repeats work.
  If the app was closed, it's built the next time you open it.
- Today shows "Your update for Chad is ready" until you press Create Outlook draft or Copy. The Wrap up screen
  mentions it too. Nothing is ever sent for you.
- Under the subject, a Covers line says which days the draft covers, who built it, and whether you've edited it or taken
  it to Outlook.
### Changed
- The draft is now built by the app itself (same layout as before), so it's ready even when the page isn't open.
- Until you edit it, the draft keeps its numbers up to date as data arrives. Once you edit it, the schedule leaves it alone.
  Regenerate still rebuilds it on purpose.
- Changing the length or a section now rebuilds the draft right away (it asks first if you've edited it).

## 0.19.0 — 2026-10-21 — At A Glance periods
The date menu has the periods you use, and the bars under each number follow it.
### Added
- Last 90 days and This year in the At A Glance date menu (with Last 7, 28 and 30 days).
### Changed
- The date button names the period ("Last 30 days"); the dates sit beside each choice in the menu.
- Trial to paid's change is a percent change, like the other cards (a rise from 10.7% to 14.3% shows as 33%).
- The labels under each number are gone; a warning still appears there if the trials pull failed or is stale.
### Fixed
- The bars under each number cover the same days as the number: a bar a day up to a month, weeks for 90 days,
  months for this year. Before, they always showed the last 12 weeks.

## 0.18.1 — 2026-10-21 — Backed up to GitHub
### Changed
- The whole app (code and history, not your data) is now backed up to a private GitHub repository, which is also
  where the morning trials pull drops its numbers.

## 0.18.0 — 2026-10-21 — Free trials arrive on their own
Free trial starts and trial-to-paid now fill in every morning from Power BI, and Today shows the last 30 days.
### Added
- Free trial starts and trial-to-paid load automatically each morning from the Free Trial Waterfall model, with
  history back to July 2024 so last-year comparisons work right away.
- Under each At A Glance card: the days it covers ("Through Oct 20"; for trial-to-paid, which trials).
- A warning on the trial cards when the morning pull failed or the numbers are more than 3 days old, with the reason
  on hover.
### Changed
- Today and the Loops page default to the last 30 days (was 28); "Last 30 days" replaces "Last 28 days" in the menu.
- Trial-to-paid counts trials that paid within 30 days, read from the trials that started 30 days earlier, so the
  rate isn't dragged down by trials that haven't had time to convert.
- Each card ends on its own latest day, so Sales running behind no longer cuts the trial numbers short.

## 0.17.1 — 2026-10-21 — Changelog polish
### Changed
- The Changelog page drops its subtitle.

## 0.17.0 — 2026-10-21 — Admin menu and changelog
A home for the app's own settings, starting with this page.
### Added
- Admin menu at the bottom of the sidebar.
- Changelog page: every version since Oct 9 with what changed, plus the version that's running now.
- The page tells you when a newer version is waiting for a restart.
- "Changelog" in Ctrl K search; Claude can read the changelog too.

## 0.16.1 — 2026-10-21 — Notebook polish
### Changed
- Notebook menus are simpler: no descriptions or icon tiles.
### Fixed
- Collapsing the open page's folder in the sidebar now stays collapsed.
### Added
- Double-click an image to see it full size.

## 0.16.0 — 2026-10-21 — Notebook images, embeds and tables
### Added
- Paste or drop images into a page, or use /image.
- /embed turns YouTube, Vimeo, Loom, Figma and Google Docs, Sheets and Slides links into players.
- Captions under images and embeds.
- A toolbar for tables: add or remove rows and columns, header row.
- Uploaded images are included in backups.

## 0.15.0 — 2026-10-21 — Notebook page links
### Added
- Type [[ or @ to link another page, or to create a sub-page in place.
- Links always show the page's current title; a trashed page shows struck through.
- "Linked from" and Sub-pages under each page.

## 0.14.0 — 2026-10-21 — Notebook page tree and Trash
### Added
- Rename, move, duplicate and favorite pages from the sidebar; drag pages and folders to rearrange.
- A Trash you can restore from, with Empty Trash.
- Ctrl K search finds notebook pages and words inside them.

## 0.13.0 — 2026-10-21 — Notebook block editing
### Added
- The / menu for adding any kind of block.
- A handle beside each block to drag it, turn it into something else, duplicate or delete it.
- Indent with Tab, and tight or loose spacing.

## 0.12.0 — 2026-10-21 — Notebook — milestone
Notion-style notes inside the dashboard.
### Added
- A Notebook tab with folders, pages and sub-pages.
- An editor with a formatting toolbar that saves as you type.
- If Claude and you edit the same page, neither overwrites the other.
- Claude can read, write and search your notes.

## 0.11.0 — 2026-10-20 — Daily backups
### Added
- A copy of the database every day before anything changes (kept for 14 days).
- Back up on demand from the app or through Claude.
### Changed
- Fixes and tidying from an engineering review.

## 0.10.0 — 2026-10-20 — People and multiple owners
### Added
- A people list to pick owners from, with roles.
- Tasks, subtasks and tests can have more than one owner, shown as stacked avatars.
- Archive someone without losing their name on past work.
- Group by Owner lists a task under each of its owners.

## 0.9.0 — 2026-10-20 — Links on tasks, tests and campaigns
### Added
- Attach links to tasks, subtasks, tests and campaigns, at the top of the comment drawer.
- The Friday update lists the links on finished tasks and closed tests.

## 0.8.0 — 2026-10-20 — The completion moment
### Added
- Marking a task Completed gives a short burst of sparks, then it folds away.
- "Hide completed" filter, on by default.
### Changed
- Group counters count open tasks; an empty group shows a check.

## 0.7.1 — 2026-10-20 — Board and comment fixes
### Changed
- Closed project and test groups start collapsed.
- A collapsed project shows how many tasks it holds.
- Comments show the date and time they were written.
### Fixed
- The Loop and Channel pickers respond faster.

## 0.7.0 — 2026-10-20 — AI search report
### Added
- A redesigned AI search report: AI referral sessions against key events, crawler activity,
  GSC and Bing AI signals, top pages and bots.
- A check of which signals actually predict outcomes, and how AI traffic relates to revenue.

## 0.6.0 — 2026-10-15 — Campaigns — milestone
Group work for a push like BFCM.
### Added
- Campaigns with an objective, success metric, dates and workstreams.
- A campaign Overview: progress, what needs a look, workstreams and a timeline.
- The campaign's Tasks tab is the full Projects board, scoped to that campaign.
- Key dates on the calendar, campaign tags on tasks and Today, and a Campaigns section in the Friday update.

## 0.5.0 — 2026-10-13 — Runs quietly in the background
### Added
- Start the dashboard with no window open, and stop it again.
- A server log for startup problems.
- The app's own icon in the browser tab.

## 0.4.0 — 2026-10-12 — Drag to reorder
### Added
- Drag tasks, subtasks, tests and groups into your own order.
- The "Other" loop for work outside the growth loops.
- The database is copied before every upgrade.

## 0.3.0 — 2026-10-12 — Daily wrap-up — milestone
### Added
- A Wrap up screen at the end of the day: a note and tomorrow's Top 3.
- A gentle prompt at wrap-up time, and last night's note on Today.
- Unfinished Top 3 items carry over to the next day.
- A record of what happened each day and when the app was in use.

## 0.2.0 — ~2026-10-11 — Real data on every page
### Added
- The design pages show your real tasks, tests, calendar and KPIs and save edits as you make them.
- Subtasks under tasks, with their own comments.

## 0.1.0 — 2026-10-09 — Command Center is stood up — milestone
The first version: a design and the engine under it.
### Added
- The design: Today, Projects (table, board and timeline), Tests, Calendar, Reporting and the Weekly update.
- A local server and database on this computer for tasks, tests, KPIs, reporting tables and the calendar.
- Claude can read and update everything through the dashboard's connection.
- Top 3 capped at three, and growth compared with the same weekday last year.
