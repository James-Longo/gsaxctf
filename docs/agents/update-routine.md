# Site update routine: agent procedure

This is how the site gets updated. It replaces the weekly GitHub Action
(whose schedule is off; a manual run remains as a fallback). It runs as a
scheduled agent task on James's computer, because two
steps need an agent: Five K Sport results are read in a browser, and QAQC
problems are settled by reading the results.

Code steps are `python3 -m backend.routine <step>` (backend/routine.py).
Work from the repository root. Never run destructive git commands. Do not
deploy if any step below fails; report instead.

**Scope: the week's results only.** The routine ingests the recent results of
the season(s) in progress and reruns what is downstream of them, nothing else.
Older seasons are another process's work (James, 2026-10-26: "for the monday
updates, i just want to ingest recent results and rerun anything that's
downstream of them. i'll have another process work on older data"). So:

- the scrape reads only the current season's sub5 index (`routine scrape`
  does this); an older file sub5 newly links is left for the other process;
- a parser fix made for a new file re-parses only that week's files; older
  files with the same layout are listed in the report as leads, not re-parsed;
- a school string in a new file is settled with a per-meet rule
  (`FILE_RULES` / `FILE_CODES` scoped to that file's stem and year), never a
  global alias, and after the catalog rebuild `store_drift` must show no
  change outside the current season's team-seasons; a change there means the
  rule leaked: narrow it, or leave the string unidentified and report it;
- a rebuild after a change to this season's files (a parse fix, a
  `meet_scope` entry, a per-meet school rule) is the one-season rebuild,
  `python3 -m backend.scraper_v2 --resync-only --years YEAR --season SEASON`
  (about 3 min, most of it the athlete catalog), never the full one (about 9
  min, plus 2 for the school catalog); settle the scope and school strings of every
  new file from its parse first, so the run rebuilds once, not once per
  decision. The same drift rule applies. Only a global alias change needs the
  full `--resync-only`; a one-season rebuild that changes the team names the
  matcher learns prints a WARNING and asks for the full one;
- no database audit, and no rebuild of past seasons' predictions.

## 1. Plan

`python3 -m backend.routine plan` prints what is in season (from the
results' own season windows), whether Five K Sport applies (cross country),
how many Five K Sport files are pending, and whether the XC postseason
predictions are due.

Start in the main checkout (/home/james-longo/Projects/gsaxctf) on `main`
with `python3 -m backend.routine sync`. Never work in a folder under
`.claude/worktrees/`: those are other sessions' checkouts with work in
progress (on 2026-11-16 the routine ran inside one because the main checkout
was stale, and its files mixed with that session's edits). `routine plan` and
`routine publish` refuse to run anywhere else.

`routine sync` (also run by `plan` and `publish`) makes the checkout current
and sends up whatever is waiting in it, so the site never waits on this
computer: it takes in the older-data loop's pushes, rebases commits other
sessions left unpushed on main onto origin/main and pushes them, and keeps
uncommitted edits (--autostash). Commits that clash with origin/main are
parked on a `stranded/<date>-<sha>` branch (pushed to GitHub too) and main
continues from origin/main; name that branch in the report. A clash or a
stranded branch is never a reason to skip the week's update (on 2026-12-21
two unpushed simulator commits stopped the run and the weekend's meets did
not go up). Stop only if `sync` itself fails, and report its error.

`routine plan` sets a lock that holds the older-data loop's pushes until
`routine publish` clears it. A run that ends without publishing (between
seasons, or a failed step) runs `python3 -m backend.routine unlock` last.

## 2. Scrape and parse

**Between seasons** (no season in progress and none in its late-postings
window) the run is a check for recent results and nothing else: report "no
new results" and stop. Nothing is in season, so nothing downstream changes.

**In season, every run rebuilds everything downstream**, new results or
not (James, 2026-12-08: "make sure every monday routine also regenerates
all the downstream products on the site"). A Monday with nothing new still
runs `routine sources`, `routine downstream` (step 4), `check` and
`publish`; on 2026-12-07 the run stopped at "no new results" and the
site's postseason page was left without the season's products.

**Sources: sub5 is one of several.** sub5 can lag for weeks or have no page
for the season at all (on 2026-12-07 sub5's 2027 Indoor page was a 404 and
the run missed EMITL Meet 1B, Dec 5, that MileSplit had posted). The site's
results come from many sources (2026: MileSplit supplied 49 of 123 Indoor
files, 106 of 206 Outdoor, 166 of 192 XC; the southern Maine conferences
are mostly there), so every in-season run sweeps them all:
- sub5 (`routine scrape`);
- MileSplit, the season's meet listings against the ledger
  (`python3 -m backend.routine sources`: refetched list pages, Indoor
  YEAR's December meets from the previous year's list; prints each
  missing high-school and middle-school meet). Fill each one as in
  "MileSplit validation" below;
- Five K Sport in cross country (step 2 below);
- for a meet the ledger has from no source, the timer's own posting
  (Lancer Timing, milesplit.live, Down East Sports Timing), athletic.net
  and tfrrs, as `docs/agents/missing-meets.md` lists them.

1. `python3 -m backend.routine scrape` -- sub5 index pages for the season(s)
   in progress; new result files are downloaded, parsed and synced into the store; the
   manifest, meet links and athlete catalog are rebuilt. A new youth/USATF
   or college meet is listed in `backend/data/meet_scope.json` (see
   `docs/agents/missing-meets.md`, "Not school track") and the sync rerun.
2. If cross country is in season and Five K Sport files are pending: follow
   `docs/agents/fiveksport.md` with the built-in browser (tall viewport,
   OPEN_VIEWER_JS, EXTRACT_JS, `save`), then
   `python3 -m backend.fiveksport sync <year>`.

## 3. QAQC

`python3 -m backend.routine qaqc` verifies every meet's team scores against
the official scores in the file and reports the meets added since the last
run (verified / mismatch / no rankings). The first run only records a
baseline.

`routine qaqc` lists every meet added since its last recorded run. Read only
this week's meets of the season in progress (the files the scrape, Five K
Sport and MileSplit steps added); older meets in the list are not this
routine's work.

For each **mismatch** in the new meets (most are rare, so read each one):
1. Open the source file (`backend/data/sub5_archive/<year>/<season>/...`)
   and the parse (`backend/data/parsed_results/...`).
2. Decide: parser error (fix the parser if it is a pattern, with a test in
   backend/tests/test_parsers.py, re-parse only this week's files that have
   the pattern) or source error (the official scores disagree with the
   file's own results; leave it and note it in the report).

**Odd sections** (`odd_sections` in the same report; qaqc check 16): an event
at one new meet whose *median* mark belongs to another event, such as a
"Girls 200" field with 800 times (`looks_like` names the nearest event), or
`no event (mark format?)` when the marks fit no event. Score verification
misses these when a file prints no team scores. Each flag is judged on the
whole field, so one runner's great or bad day never trips it. Real fields
do look unusual, though (kids' meets, beginner middle school throws, New
England finals), so never drop or relabel rows because of a flag alone:
1. Read the source around that event. If the source shows the event the
   parse gave it (a genuinely slow or strong field), it is fine; say so in
   the report.
2. Otherwise fix the cause like a mismatch: the parser (missed event or
   gender header, meters read as feet-inches, columns crossed), or a
   transcription for a one-off layout. Field relay team totals ("Brewer A"
   in shot put) are expected at relay meets; the catalog, record boards and
   predictor already leave them out.

**MileSplit Live gaps** (`live_check` in the same report): a new MileSplit
file whose results text left out events, relay legs or team scores that the
meet's MileSplit Live page shows. Read them there
(`docs/agents/missing-meets.md`, "MileSplit Live") and verify the file.

`unreadable_times` lists marks such as "7:70" (seconds over 59), always a
parse or source error: find the right time in the source.

**Outlier marks** (`outliers` in the same report): a new mark at least 1.6
times better than the same runner's median in that event (faster or
farther). Most are real (middle-school runners improve fast, beginner
throws jump), but a 2026-11-16 review of 35 such marks found 7 errors that
the sheets themselves print: a 6th-grade 800 at 1:40.26 (his others 3:32-3:43),
7th-grade long jumps of 23-02 and 21-08 in a field under 14 feet, a shot put
line copied from the athlete tied with her, and two name swaps between
teammates. Read each one on its sheet together with its section (places,
neighbours, heading, the runner's other events that day) and decide:
1. real (printed, and in order in its section): keep it;
2. a parse error: fix the parse;
3. two teammates' names swapped (each one's marks elsewhere fit the other's
   line): swap the names back, with a note in the file;
4. impossible on the sheet: look for the meet's other copy (MileSplit page,
   the timer's own file) for the right mark; if none prints it, drop the row
   and say why in the file's notes.
Never drop a mark only because it is a big improvement.

**Race checks** (`wrong_distance` and `misplaced_marks` in the same report;
backend/race_checks.py). They cover every meet of the season in progress, not
only the new ones: a first meet can be judged only once its runners have raced
elsewhere. A flag is listed until a run publishes, then not again.
- `wrong_distance`: most runners of one race are off the same way against
  their own marks at other meets that year. `ratio` is the race against those
  marks (1.9 = nearly twice as slow), `fits` the events that would explain it.
  Read the sheet and the meet's other copy. Relabel the race only when `fits`
  names an event the meet would have held and the marks suit it. When every
  time is off by about the same amount and no event fits, keep the places and
  points and set the marks to NT, with a note. A slow race on a long or soft
  lap, an early-season race or a handful of beginners is real: leave it.
- `misplaced_marks`: one mark is clearly better than the place above it while
  the rows around it are in order. Read the sheet, then the athlete's other
  marks. A tie or another copy that proves the right mark: correct it. A mark
  the athlete's others rule out: no mark (ND in field events, NT in races),
  place kept. A mark the athlete's others support: the place is the error;
  leave it.
A correction to a file with a transcription (`backend/data/transcribed`) is
made in both, or the next read of the sheet brings the old mark back.

`python3 -m backend.track_sanity --season <Indoor|Outdoor> --show "bare number
among feet-inches" <year>` lists field marks printed as a bare number ("2.75")
in a section otherwise in feet-inches: sheet junk, usually last place. Drop
those in this week's files, with a note.

**Parse confidence** (backend/meet_ledger.py): after the QAQC steps,
`python3 -m backend.meet_ledger signoff --auto` signs off the new files whose
team scores verify exactly with every school identified and nothing
flagged. `python3 -m backend.meet_ledger review 20` then lists what still
needs a reader, worst first. A `changed` file (signed off, but its source or
parse has moved since) comes first: compare the new parse with the source;
if it is right, sign it off again, and if the parse got worse, fix the
parser. Report the counts per confidence level.

**Gender conflicts**: `python3 -m backend.athlete_catalog stats` reports
`gender_conflicts`, runners whose results are filed under both genders
(the catalog keeps them one runner; the store id has no gender). A new one
usually means a race the parser read as the wrong sex: its `other` races in
`gender_conflicts` (backend/data/athlete_catalog.json.gz) name the meet.
Check new ones in this run's meets against the source file and fix the
parser if it is a pattern.

**MileSplit validation** (`docs/agents/missing-meets.md`, one subagent,
one season at a time):
1. *Gaps*: `python3 -m backend.routine sources` (the seasons in progress:
   MileSplit's list pages refetched, since cached ones never show meets
   posted since, then the ledger's missing meets). Each missing high-school or middle-school meet
   is filled in the order of the procedure: sub5, the Internet Archive, the
   host, MileSplit (or marked as one we hold, with `match`). Re-check the
   season's entries in `backend/data/missing_meets_not_found.txt` each run
   (delete the meet's cached page in `backend/data/milesplit_cache` first):
   results posted late fill them in. The 2026 WMC Championship, Cape
   Elizabeth and Greely meets showed a single stray result line for weeks,
   then their race files. An entry that says "Pro only" or "no text" is read
   from MileSplit's formatted view in the built-in browser (missing-meets.md,
   "MileSplit rules"). Check a `match` by meet name, not by the weekend: the
   ledger once matched the KVAC championships' listings to the PVC
   championship files of the same weekend, which hid two missing meets.
   Convert a MileSplit meet with `MSMODE=1` only when it is a middle-school
   meet; on a high-school meet it files runners under the middle schools.
   MileSplit sheets cut names at a fixed column ("Elizabet Massaga Luzolo",
   "Stevens-McCadney, Jazmin"); restore a cut name from the same runner's
   other meets that season (same school), relay legs included.
   For a track season in progress, `python3 -m backend.track_qualifiers
   --season <Indoor|Outdoor> --list <year>` lists state-meet entrants with no
   season mark: each one is a missing meet to find (sub5, MileSplit,
   athletic.net), or an entrant in an event they never ran in-season.
2. *New school records*: every record-board change this run (a new best in
   an event for any team, `ui/src/records.js`) is checked against the
   meet's MileSplit page. A disagreement is settled by the procedure's
   "MileSplit wins" rule and reported. Then `npm --prefix ui run
   check:boards` compares GSA's records with its Drive record boards
   (`ui/src/officialBoards.js`); report each FAIL (a new GSA record the
   board sheet lacks, or a board mark the results are missing).
3. *Mismatches*: a meet whose team scores still mismatch after the step
   above is checked against MileSplit the same way.

Five K Sport files are verified by `fiveksport sync` (every high-school
results file with a team sheet must say `verified`).

**Athlete identity**: `python3 -m backend.athlete_catalog build` and `apply`
settle every spelling pair by rule (same team, never in one race, nothing in
the results against it; see the module docstring). Nothing is reviewed by a
person. Report the stats line.

**Grades**: a result with no printed grade gets `grade_est` from the
runner's class year. Runners whose printed grades disagree, or whose class
year puts a season outside a school career, are cases in
`backend/data/grade_review_queue.json`. Cases among this season's runners
go to a subagent following `docs/agents/grade-review.md`; import its
decisions with `class-import`, then `build` and `apply` again. Report the
`class_issues` count.

## 4. Downstream products

`python3 -m backend.routine downstream` rebuilds every site product of the
seasons in progress, on every in-season run: the one-season resync (store,
manifest, meet links, athlete catalog and registry, Owen's Predictor), the
track championships' results (`backend/track_champ_results.py`; the
Postseason Simulator compares its season-marks simulation with them), the
XC course table in cross country, and the XC postseason predictions while
the season's championship meets (backend/data/xc_groups.json) are still
ahead, and once more the Monday after the last one. About 3 min per season,
more when the XC predictions run. Past seasons' products are not rebuilt
here (they follow corrections to older data). Run it after QAQC fixes, so
it rebuilds once. Check each product as listed in the "What new data
feeds" table.

The site's Postseason Simulator runs in the browser on this season's
results only (James, 2026-12-08); it needs no prediction file.

Each season, before the first championship meet, check
backend/data/xc_groups.json against the coaches' schedule (dates, venues,
conference membership and divisions) and record the source in its
`sources`.

## 5. Check, publish, report

1. `python3 -m backend.routine check` -- production build and tests,
   after `routine downstream` (step 4).
2. `python3 -m backend.store_drift 25` lists team-seasons that lost results
   since the last commit. Every one must be a current-season team-season
   with its reason traced (rows moved to the right school, a duplicate
   removed). A drop in an older season means a change leaked outside this
   week's results (see Scope): undo it before publishing.
3. Commit any code fixes made in step 3 with their own message first.
4. `python3 -m backend.routine publish --yes -m "data: routine update <date>"`
   commits the data and pushes. The push is the deploy: GitHub Pages
   rebuilds the site (.github/workflows/deploy-pages.yml). Confirm it with
   the run of this commit, not just the newest run (that can be an earlier
   push): `gh run watch --exit-status $(gh run list --workflow deploy-pages.yml -L5 --json databaseId,headSha -q ".[] | select(.headSha == \"$(git rev-parse HEAD)\") | .databaseId")`.
5. Report to James (the run's final message): new meets and performances,
   QAQC results (mismatches, odd sections, unreadable times and race checks, and what was
   done), Five K Sport files added, the athlete catalog stats line,
   downstream products rebuilt (and XC predictions published or skipped), leads for the older-data process
   (older files with a pattern fixed this week, old files sub5 newly links),
   Pages deploy result. Keep it short.
