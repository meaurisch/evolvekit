# The evolvekit app

The app is how someone who is not a programmer tunes an application with
evolvekit: pick the application, bring the cases, say what may change and
what counts as better, press Start, and read the answer — in the browser, on
your own computer. Under the hood every study is an ordinary evolvekit run
(see [Harnesses and studies](reference.md#harnesses-and-studies)); the app
asks the questions and explains the answers.

![Home](app/home-light.png)

It follows the computer's light or dark setting (`?theme=light` or `?theme=dark`
in the address forces one) and works down to a phone's width.

## Starting it

```
python -m evolvekit app
```

It opens your browser at `http://127.0.0.1:8780/?token=…` and prints that
address. The address carries the key of this launch: open it as printed (a
bookmark of the bare address, or the page from an earlier launch, shows one
sentence asking you to), and the page keeps the key for as long as the tab is
open. Keep the window it runs in open while you work; closing it stops the
app, not the studies that are running — they carry on, and the app shows
them again when it is back. The app from the installer has no window: see
[From the installer](#from-the-installer-windows) for how to stop it.

| Option | Does |
|---|---|
| `--home DIR` | the library to use (default: `EVOLVEKIT_HOME`, else `~/evolvekit`) |
| `--port N` | the first port to try (default 8780) |
| `--no-browser` | print the address instead of opening a browser |
| `--shortcut` | Windows: put `evolvekit.cmd` on the desktop, which starts the app with a double-click; with the installer, the shortcut starts `evolvekit-app.exe` |
| `--service` | no browser or console: the app logs to `<home>/app.log` (rotated at 5 MB, two kept) and keeps campaigns' windows; `study open` starts it this way |
| `stop` | `evolvekit app stop`: stops the app of this library cleanly (exit 1 when it did not stop within 10 s) |
| `install-startup` / `uninstall-startup` | start `app --service` at logon, or no longer. Windows: registers (or removes) the logon task "evolvekit app" and prints what it runs; macOS and Linux: prints the launchd agent or systemd unit to install, and the commands. On Windows this is not yet tried on a real logon |
| `--clock ISO --clock-speed N` | a rehearsal clock for campaigns, from `ISO` (local when it has no zone) at `N` times real time (1 to 3600): windows follow it, runs keep real time; Home says so |

A second `evolvekit app` on the same library opens the first instead of
starting another.

### From the installer (Windows)

The installer is one zip, `evolvekit-app-<version>-win64.zip`, from whoever
builds evolvekit for your team (`python tasks.py dist`); it needs no Python.
Extract it into a folder of your own (Downloads, Desktop, Documents — never
`C:\Users\<you>\evolvekit`, which is your library) and double-click
`evolvekit-app.exe`: after Windows's *Extract All* it is in
`<zip name>\evolvekit-app\evolvekit-app.exe`, one folder further in than the
folder Extract All makes. The exe is unsigned: if SmartScreen says *Windows
protected your PC*, choose *More info*, then *Run anyway*, for a zip from your
team only; if Windows or an antivirus blocks it with no *Run anyway*, ask your
IT team. The browser opens at the app; double-clicking again opens the app
that is running. Having no window, it logs to `<home>/app.log` as the service
does. If no browser opens, run
`"<the app's folder>\evolvekit-cli.exe" --no-browser` from a terminal in a
folder of yours: it prints the address. PyVRP is not inside: install
`pyvrp-1.0.0.zip`, which comes beside the app's zip, from Home.

**Stopping it:** Settings → *Stop the app*, or `evolvekit app stop`
(`"<the app's folder>\evolvekit-cli.exe" app stop`). Runs that are going carry on. Your library stays
`C:\Users\<you>\evolvekit` (or `EVOLVEKIT_HOME`), never the app's folder.
**Updating:** never extract a new zip over a folder whose files are in use: a
study that is running holds them. When Home shows no study running, stop the
app and extract over the old folder; while one runs, extract into a new folder
and start it from there (make the shortcut and the logon task again from the
new folder if you use them). The reference's
[For planners: the installer](reference.md#for-planners-the-installer) has the
rest: the command line, updating and removing.

### The app as a service

A study with a `schedule` (a *campaign*, see the reference's
[Studies over time](reference.md#studies-over-time)) starts, stops and carries
on at its windows only while the app runs. For that the app can run without a
browser or a console:

```
python -m evolvekit app --service
```

It keeps the windows, and writes what it does to `<home>/app.log` (rotated at
5 MB, two kept; what the ticker prints goes there too, one line for every
start, resume, continuation and stop of a campaign). The log is private to
you (as private as your user folder, and mode 0600 where the system has
modes) and never holds the key of the launch: it says `the key is in app.json`
instead. `evolvekit study open NAME` starts the app this way when none runs. A
second `evolvekit app`, `--service` or not, finds the first and opens it (a
service says `already running` in the log and ends).

`evolvekit app stop` ends the app of this library cleanly, and exit 1 if it
did not stop within 10 seconds. To have it at every logon:

```
python -m evolvekit app install-startup
python -m evolvekit app uninstall-startup
```

On Windows the first registers the logon task "evolvekit app" (it starts
`pythonw.exe`, or the installed app's `evolvekit-app.exe`, with no console
window; it does not end after 72 hours or stop
on battery) and prints what it runs; the second removes the task. There is one
such task per user, so one library starts at logon: the last one installed.
Installing it for another library replaces the first one's task, and says so
(*it replaces the task for &lt;the other home&gt;: there is one logon task per
user, so that library no longer starts at logon*); `uninstall-startup`
removes the task whichever library it starts. On macOS and
Linux they print the launchd agent or systemd unit, and the commands to
install or remove it. The logon task is untried on a real Windows logon.

A scheduled session keeps the computer from sleeping until its window ends,
and through a final check that runs past it; `schedule: {keep_awake: false}`
in `study.yaml` turns that off, and a session you start by hand never does it.
If the app was not running when a window started, Home says so (*the window
of Sat 14 Nov was missed: the app was not running*) and the run starts late,
in what is left of the window.

### Rehearsing a campaign

A weekend takes two days. To see a campaign work, start the app with a
rehearsal clock:

```
python -m evolvekit app --service --clock 2026-11-13T17:30 --clock-speed 120
```

The windows follow a clock that starts on Friday 17:30 and runs 120 times
faster than real time (`--clock-speed` is 1 to 3600), so Monday 08:00 comes
about half an hour later. The runs keep real time: they spend real search time
(it is the windows that are speeded up), and the study's hours are real
hours. Home says the rehearsal is on (*Rehearsal clock: Fri 13 Nov 17:30, 120 ×
real time. Times of the windows follow this clock; other dates are the real
time.* — a run's *today 17:19* is real time; the Study page says it too, above
its notices), and each line in `app.log` for a campaign gives both times
(`2026-11-14T01:10:00+01:00 rehearsal · 2026-11-13T18:12:03+01:00 real · …`).
A run is given more search time only when ten real minutes of its window are
left, so windows shorter than ten real minutes never give a run more time: at
120 × a 01:00–06:00 night lasts 150 real seconds, and its runs start, stop
and resume but are never continued (a fresh run may stop before its first
round). Rehearse at a speed where a window lasts at least ten real minutes,
or rehearse a weekend (its 24-hour windows last 12 real minutes at 120 ×).
Open the app as usual (`python -m evolvekit app`) to look at it: it opens the
service already running. `evolvekit app stop` ends the service, and the
clock with it. A clock cannot be set on an app that already runs (stop it
first), and nothing sets it by accident.

The app answers only to this computer: it listens on 127.0.0.1, refuses
requests that name another host, accepts changes only from its own page, and
answers nothing but that page without the key of this launch — so another
program on the machine that knows the port cannot drive it.

## Your library

Everything the app knows is in the library home, so it can be closed and
opened again at any time:

```
~/evolvekit/
  settings.yaml        the AI provider and models, the applications used before
  .env                 API keys: written by the app, never shown again
  app.json             while the app runs: where it is, and the key of this launch
  app.log              what `app --service`, or the installer's double-clicked app, did (no key in it)
  clock.json           only during a rehearsal (`app --clock`), while that app runs
  harnesses/           harnesses you installed
  studies/<name>/      one folder per study: study.yaml, the pinned harness,
                       cases/, inputs/, preview/, runs/
```

A study folder is self-contained: copy it to another computer, point it at
the application there, and it runs.

**One library, whoever made the study.** The command line
(`evolvekit study …`, see
[A study from the command line](reference.md#a-study-from-the-command-line))
reads and writes the same library through the same code. A study made on the
command line appears on Home, with its state and its answer; a study made
here can be started, watched and read from the command line; and a study
started from either runs the same way, whether the app is open or not.
`evolvekit study open NAME` prints the study's address in the running app —
starting the app, without a browser window of its own, when none runs — and
opens it.

**`app.json`.** As soon as the app is listening it writes `app.json` in the
library home, and removes it when it stops cleanly:

```json
{"pid": 1234, "started_at": "2026-11-07T10:00:00+00:00", "host": "127.0.0.1",
 "port": 8780, "url": "http://127.0.0.1:8780/?token=…"}
```

That is how a command finds the running app. The `url` carries the key of
this launch, so the key is on disk while the app runs. That is a deliberate
choice, and acceptable for the same reasons the app is safe at all: the file
sits beside `.env`, which already holds your API keys; it is private to you
(on Linux and macOS it is made readable by you alone, mode 0600; on Windows,
which has no such mode, it is as private as the folder it is in, your user
folder by default); and the app's other protections stay —
it listens only on 127.0.0.1, accepts changes only from its own page, and
answers no API call without the key. A file left behind by an app that is no
longer running (its process is gone, or the process with that number is not
the app that wrote it) counts as "not running": it is ignored, removed, and
written again by the next app.

**Home** shows your studies as cards: each says where the study is
(*Running · round 7 of 12*, *Queued*, *Finished · 4 held-back cases*), its
answer with the likely range, and Pepper — the app's butterfly — in the
study's phase: eggs for a draft, a caterpillar early in the search, a cocoon
late in it and during the final check, and a butterfly when it is done
(bright when the answer is *use it*, in quiet colours otherwise). A draft
says what Set up still lacks by its row's name (*Set up not finished: Goal*),
or *Ready to start: not started yet* when nothing is missing; under a *keep*
whose held-back cases all improved, the card says why it is still keep
(`why_keep`), right under the verdict's line. Every card
has a menu (⋯): *Rename*; *Duplicate* — a new study with the setup and the
cases, not the runs; *Compare with…*; *Past runs*; *Save as zip*; *Archive* —
kept, but out of the way, under **Archived** until *Restore*; and *Delete*.
Nothing is deleted at once: a deleted study waits under **Deleted** for 7
days — an *Undo* bar offers it back for ten seconds, and the Deleted tab has
*Restore* for each. A study that is running, or waiting its turn, can be
neither renamed, archived nor deleted. One click away under the cards:
*Applications* (the harnesses you can tune, and installing one), *Add a
harness or zip* (a study zip dropped there becomes a study), *Compare two
studies* and the *Library folder*.

**What we learned.** One page per application, at *What we learned* on Home
(the link under the cards goes to the application of your newest finished
study) and beside each application in *Applications*. It lists the finished
studies on that application, each with its own verdict line, and then a table
with a row for every setting that was tuned: *Tuned in* (how many studies),
*How strongly it went with the measure (0 to 1, not proof)* (a bar and a figure such as
`0.42 · from 2 studies`, or *not enough tries to tell*, or, when the studies
that measured it could not tell it from chance taken together, *the study
could not tell it from chance* / *together, the 3 studies could not tell it
from chance*), *The searches leaned
to* (each setting's median of the studies' search-best values, for a choice
the value most of them had and none on a tie, as `4 (search, not checked)`),
*Winning values* (`12 in Depot spring (1 Oct)`, or *none yet*) and *Winners
moved it* (*up*, *down*, *both ways*). That strength is how strongly a
setting's values went with the measure in the searches, and a sentence under
the table says so: *0 means the setting did not go with the measure in the
searches, 1 that it went with it every time. It comes from the searches, not
from final checks: it says which settings are worth tuning, not which value
wins. A strength is shown only when the studies that measured it, taken
together, could tell it from chance (under 10 %).* (A setting that does nothing
is shown after three studies in about 8 %; [docs/reference.md](reference.md)
gives the measured rates.)
It is not proof of anything, and the page claims no gain of its own;
where the searches leaned is a search figure, never a winner. A winning value comes only from a study whose
final check said *use it*. What could not be read across (a setting the
application no longer has, or one whose meaning changed) is listed under
*Left out*.

## A study, from start to answer

The app has four pages for a study: **Start a study**, **Set up**, the
**Study** page, and — one click away from it — **Compare**. Everything is
saved as you go.

![Start a study](app/start-light.png)

**Start a study** asks four things on one page:

1. **Application** — which application (a *harness* connects evolvekit to
   one — PyVRP and a demo come with evolvekit, colleagues send others as
   `.zip` files) and where it is on this computer. The app looks in the usual
   places and asks each one, so the right one says *PyVRP 0.14.0 · Found on
   this computer*; *Other* lists what it found, browses, or takes a pasted
   path.
2. **Kind of study** — the harness's templates (better settings, better
   data, or a change to the application's code, such as the demo's
   *Shorter tours by changing the solver*), or blank.
3. **Cases** — the requests to work on: drop files or a folder, choose
   them, give a folder's path, or use the harness's samples. Every file is read
   at once; one that cannot be read is named and left out. A few cases are
   **held back**: the search never sees them, and at the end the best result
   is checked on them — the *final check*. The strip under the drop zone shows
   every case by size, held-back ones filled, with one sentence on how firm
   the answer can be (*4 held back: a fair answer for a clear, consistent
   gain*); *Which ones?* swaps any case, or removes one (with Undo).
4. **Name**.

*Next: set up* starts the **preview** in the background: the smallest case
solved once at the starting values — proof that everything works, every
measure's value today, and the timing the plan needs.

![Set up](app/setup-light.png)

**Set up** is one screen with three summaries, each with *Change*, which
opens a drawer on the right (full screen on a phone):

- **What to tune** — the application's settings, as its harness names,
  groups and ranks them: each *Tune*, *Fixed* or *Default*, the recommended
  ones first, and an ⓘ right after each name with what the setting does in
  plain words (*More detail* for the technical text). A tuned number has
  *Change the range*. A file of the settings you use today can be imported.
- **Goal** — what counts as better, from the harness's own measures, or a
  fill-in-the-blank measure whose choices come from your cases (*Share of
  tasks done by a vehicle class*), and an optional second goal that breaks
  ties within 1 %. A study whose `study.yaml` or template has
  [`goal.measures`](reference.md#a-trade-off-evaluatescoremeasures) shows the
  goal in words, *A trade-off between deliveries per hour and cost*, and nothing
  more: the measures are changed in `study.yaml`, and choosing a measure in the
  drawer and pressing *Done* puts that one goal in the trade-off's place.
- **Time** — the time per case (the application stops itself then; a run
  still going at 1.5 × that + 30 s counts as failed), the total time, runs
  per case, retries, and optional AI search help with a cap. Experts can set
  the combinations per round and the rounds here too.
- **When it runs** — as soon as you start it, or only in some hours: *Nights,
  Monday to Friday, 01:00 to 06:00*, *Weekends, all day*, or both, with an
  optional *Until* date. The study then runs only inside those hours, and only
  while the app is running then (see [The app as a
  service](#the-app-as-a-service)). *Start* does not start it but says when it
  will (*next window Sat 00:00*); the total time under **Time** is then the
  search time of the whole campaign, spread over as many windows as it takes.
  The plan bar then says when it would end on the windows (*starts Sat 00:00;
  about 18 min of search; done around Sat 00:18*), and when the total time is
  less than one week of the windows gives, *Search through the whole window
  (about 47 h; done around Sun 22:54)* sets the total time to the plan's
  `whole_window` hours: the week's window hours less the time its final check
  needs, so the search and the final check end inside the windows, at the time
  it names; under a rehearsal clock it names both times, *(about 47 h on the
  rehearsal clock, 23 min of real time; done around Sun 22:54)*, and sets the
  real one. *Save* says what it saved at once (*Saved: Weekends, all day*, or
  *Saved: your own windows*) and is disabled until the answer; the plan follows.
  Other windows are written in `study.yaml`.

A **code study** — one whose template changes the application's source —
shows **What may change: code** in place of *What to tune*: the source
folder and the commit it starts from, the files the search may change, and
the brief. Its drawer asks three things: the **source folder** (proposed from
the harness's own folder while the folder the study was made from still has
it; *Choose the folder*, or paste the full path of a folder inside a git
repository), **Start from** (a branch, a tag or a commit, or `working` for
the files as they are now, uncommitted changes included — nothing in the
folder is written), and **What the search should improve**, in your words.
The search may change those files and nothing else. A code study needs AI
search help (under **Time**): the model proposes each change, and with
*Claude Code here* as the provider (Settings) the coding agent also edits
the files itself, with shell access to a worktree of your repository (the
reference's [Code studies](reference.md#code-studies) says what it can reach). With *GitHub Copilot CLI*
the model proposes each change only: its agent is not verified yet. A study changes code or tunes settings,
not both yet.

Under them the **plan bar** shows what the time buys — the rounds of search,
then the final check, and when it will be done. When that is thin for what
you tune it says so and offers fixes with their consequences (*Tune the top
9* — the harness's recommended ones first; *Allow 22 h*), and when it is too
little to learn anything it says why. A study with AI help says the time the
plan counts for each change the AI writes (*about 20 s*), since the AI's
writing takes a round's time too. With only one or two held-back cases a
note under the plan says that a *use* is unlikely and to hold back more cases
for a firmer answer (the plan's `notes`); it does not stop the start, and the
Study page repeats it while the run waits and runs. *Test run* tries the study once on the
smallest case before anything is spent. One click away below: the held-back
cases, runs per case, **Rules** (combinations that may not be tried),
**Measures** (your own measures in SQL, for experts, and limits a combination
must keep), **Data changes** and AI help.

## The Study page

| Light | Dark |
|---|---|
| ![The Study page while the study runs: the strip, the best so far over time, what runs now](app/overview-running-light.png) | ![The same page in dark](app/overview-running-dark.png) |

The page is, from the top: the header (when the run ran, what it studies, its goal or
its goals in order of importance, *Past runs*, *Set up*), notices, the **status
strip**, on a run per kind of case a chip per kind, and the tabs: **Overview**,
**Combinations**, **Settings** (a code study: **Code**), **Cases**, **The run**,
on a study that trades measures (two or three, or two or more goals in order of
importance) **Trade-off**, and with AI help **AI**. The strip is whole on Overview; on every
other tab it is one row, with at most one button (*Stop*, or *Save settings file*). The
tab is in the address, so a link opens the tab it was copied from.

A *notice* is a line between the header and the strip: a campaign's next window
(a paused one has *Resume the campaign*), *Continued where it stopped, after a
restart.*, a busy computer (*Is it still fair?*),
a rehearsal clock, too few held-back cases for a firm answer, *An older run of
this study* (*See the latest*).

### The words

| Word | Means |
|---|---|
| starting point, *today* | what the application runs with now: what everything is compared with |
| combination | one set of values to try; its number is the same everywhere on the page |
| round | one pass of the search over a group of combinations |
| full look, quick look | tried on every study case; tried on a few cases and then stopped |
| held-back case, final check | a case the search never saw; the best combination against the starting point on those cases |
| cases it learned from | the study cases. A figure on them is of the best of many tries, so it is *not checked* |
| give or take | how far the end may be from the time that is said, either way |

### The strip while the study runs

The strip says the study's one answer right now: four figures over the run's
timeline.

| Figure | Says |
|---|---|
| *Now* | the round, of how many, and the runs done of the part that runs now (*58 of 144 runs done · on 4 cases*: first the quick look, then the full look) |
| *Left* | the time left, what is used, and *check included*: the final check is counted (never while a study that trades measures searches and waits for a person's pick: no check follows its search) |
| *Ends* | the day and time, *give or take* how much; before two rounds have finished, *about*. The (i) says, when the pace so far buys fewer rounds than planned, *At this pace the time buys about 2 of the 11 planned rounds.*, then what the time is based on; where the timeline lists fewer rounds than planned it ends with *The timeline shows the rounds expected by then.* (not while kinds of case are to come: the end is then the whole run's) |
| *Best so far* | one figure, on the cases it learned from, always with *Not checked yet*, and since when it has stood (*flat since round 4 (1 h 12 min)*) |

The best so far is one figure, the one `evolvekit study status` prints, in its
words; the Home card says the same. Nothing says *use it* before the final
check has decided.

The **timeline** is to scale in time: a block per round, done rounds filled, the
running one filled as its runs finish, rounds to come dashed, the final check
last. The line above the blocks is the best so far, the upright line is now, and
the band around the end is as wide as *give or take*. It is wide while the
search may settle: it may end soon, or run on. (On recorded and made-up runs the
true end lay inside the band about 95 % of the time.) A search that has settled
-- no round gained beyond the noise for a third of its planned rounds in a row,
at least 3 -- ends early, unless its rounds were set by hand, and the time it
leaves may go to the final check. A study that trades measures has settled when
no round added a combination to its trade-off beyond the noise for as many
rounds in a row, at least one more than it has measures (3 for two, 4 for
three). When every combination equals the starting point, 97 % of made-up
studies of two measures settle within 6 planned rounds, and 76 % of three
measures (a known noise, 8 combinations a round on the full cases; the
[reference](reference.md#a-study-from-the-command-line) has the whole table,
what a slow gain costs, and the numbers of a study of one run per case, whose
noise is known badly). A study whose results do not vary rarely settles on a
smooth curve: it runs its planned rounds, unless its combinations repeat one
another or lie on a plateau. "Settled" is a fact about the search, never
about the result. Under the timeline stands what the AI has spent of its cap
(*AI: $0.42 of $1.00*, or *AI: 4 requests* for a provider that counts
requests), a fact too.

Above the figures stand the state and when the last run finished (*last run
done 40 s ago*):

| State | Means | Press |
|---|---|---|
| *Queued* | it starts after another study, by itself: you can close the page | *Remove from queue* |
| *Starting* | it gets ready, or measures today's settings | *Stop* |
| *Searching*, *Searching again* | the rounds run; *again* after a stop, or with more time | *Stop* |
| *Writing changes: 7 of 12* | the AI writes this round's changes, until their runs begin (never without AI help) | *Stop* |
| *Final check* | the best combination and today's settings run on the held-back cases: *No answer yet*, and the range *So far* as a band | *Stop the check* |
| *Stopping* | it was asked to stop and is ending | |
| *Stopped by you* | where it ended, what is kept, the best so far | *Run the final check*, *Carry on* |
| *Stopped by an error* | where it stopped, and the whole error | *Continue where it stopped*, *Start it again* |

A stop keeps everything that is done. A run that has nothing to go on from
offers *Start it again*.

### When nothing moves

| The strip | Means | Press |
|---|---|---|
| *Searching · quiet, and that is fine* | a long run, within its limit: for how long nothing has finished, how far the longest run is of its limit, when it ends | nothing, or *Stop* |
| *No sign of life* (yellow) | the run stopped reporting, or one run is far past its limit: *It may be stuck in round 6*. The timeline is frozen at the last report; *Ends: Not known* | *Stop it and continue where it stopped*, or *Keep waiting*, which folds the warning until the state changes |
| *Stopped without finishing* (red) | the run's process is gone (the computer restarted, say): where it ended and why, and what is kept | *Continue where it stopped*, or after its search *Run the final check now*; *Start it again* |

![A study that shows no sign of life: the yellow strip](app/silent-light.png)

![A study that stopped without finishing: the red strip](app/gone-light.png)

*Stop it and continue where it stopped* asks once, stops the run, and goes on by
itself when it has stopped; keep the app open until then. A run that cannot go
on from there (per kind of case, a bake-off) and one of a campaign, which goes
on in its windows, are only stopped. A run that died in its final check offers
the check, not the search.

### The strip with an answer

![A finished study whose final check says use it: the verdict, its range, what changes, the held-back cases](app/overview-use-light.png)

The strip becomes the verdict when the final check has decided. Once there is a
verdict, the strip's headline and the sentence under it are the verdict's own
`line` and `advice`, word for word, as `evolvekit study verdict` prints them:
the page never composes its own. While the final check runs there is no verdict
yet, so the strip says *No answer yet*. The app decides by one fixed rule, stated
under the answer (*The rule: use it at a 95 % chance or better.*) and behind its
(i) in its own sentence: *Use when the chance of a gain is at least 95 %.* After it
the (i) says what the chance is of: *The chance of a gain is how likely the final
check's runs make it that the new settings have lower tour length than today's.*
(with the study's own goal; on a code study *the change* and *today's code*, when only
data is tuned *the changed data*, with several goals or branches *a gain by the rule's
measure*). *Decides*, on The run, says the same before there is an answer. The app
says *worse* when the chance of a gain is 5 % or less (as strict as use), and
never *use* for a change that failed more runs than today's settings did: that
is keep, and its line says so first (*Not proven on 3 held-back cases: it
failed 4 runs the starting point finished; …*). A keep's chance just above 5 %
reads *over 5 %*, never like worse's; one just under 95 % reads *under 95 %*. With no true gain, the worst
case (pure run noise) reads *use* in about 8.9 % of studies and *worse* in
about 5 %. A picked point of a trade-off is one of up to three checks on the
same held-back cases, so its rule asks more, at the level its own comparison was
declared with (*Use when every judged measure passes: a chance of at least …*;
how that level is set: [the level of a pick](reference.md#the-level-of-a-pick)).
That rule stands under a pick's answer, and its (i) says what a pick's chance is
and that the check of a pick runs the picked point and today's settings; a study
that trades measures has no rule, and The run no *Decides*, before a pick of it
is checked. The chance shown is
the chance the rule reads, so a *use* never shows a loss as its worst case.

Every estimate shows its **90 % range** (the posterior's 5 % and 95 %
quantiles) as a band through *today*, with both ends as figures in the
measure's direction (*0.8 % lower*, *5.9 % lower*; on Home and Compare marked
*low end* and *high end*), and named *90 % range* over the band, in the
sentence, the Home card, the report and the assistant's figures. Its low end is the sentence's
*at least* / *at worst* to the digit (both to one decimal): the bound the rule
reads, so a *use* reads *at least 4.5 % better … on average over 5 held-back
cases; its 90 % range is likely between 4.5 % and 8.0 % better*. *At least* is
the average over the held-back cases, so a single case below it breaks no
promise, and a *use* gives its chance in figures too (*a chance of about 97 %*,
*a chance of over 99 % (almost certain)*). The 95 % interval
stays in `comparison.json` and `.md` as `ci95`, for engineers. A study whose final check
was written before this rule keeps the rule it was decided by (*use it at a 90 %
chance or better, worst within 1 %*), with its own words, its own 95 % range and its
own decision.

- **Use it** (the strip turns orange, only then): *Probably better: 1.4 % lower
  cost, a chance of about 96 %; …*, then *Use the new settings: they are
  probably better on cases the search never saw.*; *Save settings file*, *Open
  the report*, *Copy a summary*.
- **Keep**: *Not proven on 3 held-back cases: …* (*a chance under 95 %*),
  then *Keep today's settings … for now: the gain is not proven.* When the
  search showed a larger gain, *Why keep, when the search showed 3.8 %?* draws
  both figures, and its (i) says why the held-back one is the answer.
  *Check with more runs* (twice the runs per case; The run says how many and how
  long) keeps the runs it did and adds others. It is offered
  only after a single read of the answer: the final check reads its answer
  after its first runs and, while the answer is keep and more runs can help,
  adds all its extra runs at once and reads it once more, so an answer has
  had at most two reads and the app offers no third. When only more
  held-back cases could firm the answer (`limited_by: "cases"`), the check
  adds no runs, the page says more runs would not change it (*the answer is
  set by the held-back cases, not by the runs: hold back more cases for a
  firmer answer*) and offers no *Check with more runs*. When every held-back case improved but the range still allows
  a loss, the verdict's `why_keep` stands between the line and the advice:
  *Every held-back case was lower (3.1 % and 8.2 %), but with only 2 cases
  the range is too wide to rule out a loss: hold back more cases for a firmer
  answer.*
- **One case**: *Not proven, one held-back case: 4.8 % lower tour length.*,
  then *Keep today's settings …: one held-back case is too few cases to tell
  (the 11 runs were all on it); a study that holds back three or more can.*;
  *Hold back more cases*.
- **The others**, each with the verdict's own words: *Worse* (*Start a new
  study*); *Search done*, when nothing beat the starting point or no case was
  held back (*Search for longer*); *The search did not run* (*Search 22 h
  more*); *Final check stopped*, with the range so far (*Continue the check*).

![A finished study whose final check says keep: the verdict, why keep, the settings found and not recommended](app/overview-keep-dark.png)

Beside the words stand the range and *How it ran*: the timeline as it was, and a
line (*All 14 rounds · 163 combinations tried · 17 h 42 min*). A campaign's run
says when it ran, on the window clock (*Ran in its windows: Sat 00:04 – Sun
09:27*), and a warm-started study how it compares with the harness defaults.

### Overview

**While it runs** its chart is *Best so far, over time*: every combination by
when it finished, up by its change against today on the cases it learned from.

| Sign | Is |
|---|---|
| filled dot | a full look |
| hollow dot | a quick look. It may stand above the line: only a full look, on every study case, can become the best so far |
| cross | it did not finish, or was left out |
| filling ring | running now |
| orange line | the best so far; its end is the strip's figure |
| arrowhead at the edge | further off than the axis goes |

The time to come is hatched, the final check's place marked. Hover, focus or tap
a dot for its card; click it (or Enter) to keep the card, with *Select it* and
*Details*; the arrow keys go from dot to dot, Escape closes the card. Beside the
chart: *Right now* (each run that is going: combination, case, minutes of its
time limit), *Runs that failed* by reason (*Which* opens them) and, with AI
help, *AI so far*.

**With an answer**, first what it says, then how the search got there:

- *What changes*: each changed setting as *today → new* on the range that was
  tried, the others in a line, *All settings of combination 98*. Unless the
  answer is use it is headed *Keep today's settings* (*Keep today's code* of a
  code study), and a subhead says what the rows below are: *What the search found
  (not proven, so not recommended)*, or *Nothing to change* when it found no
  change; the (i) says which settings are today's and what to hand over. After a
  pick's check the changes are the standing pick's, *What next* offers *Start a
  new study from this*, and a keep's subhead is *The point you picked (not
  proven, so not recommended)*, not what the search found.
- *Held-back cases*: how many came out better and worse, and a bar per case from
  *today*, the overall figure dashed. A case's change is the verdict's, the mean
  of the paired runs. Of a pick's check the cases are those of the measure its
  answer is read on, named in the title (*Held-back cases, on items picked*) and
  said in its direction.
- *Every measure, on the held-back cases*: today → new, and a bar to the right
  where it is better. One that moved against its direction says so before its
  figure (*worse: 1.5 % lower*); with several goals it has *See the trade-off*.
- *How the search got there*: the same chart, complete, with what the final check
  found at its right end and the checked combination marked, on *use* with its family (the
  combinations it came from, back to today's settings). Beside it
  *Best found* (the round), *Close to it* (the other full looks: *9 others within
  0.5 %, what one run varies*; *See them*) and two figures, an arrow between
  them: the one on the *cases it learned from* and the one on the *held-back cases*.

**What next**, at the foot: on a *use* first *Save settings file*, as in the
strip; on a *keep* first *A firmer answer*, whose (i) has the verdict's own
advice (*… bring more cases (other days or weeks) …*); then *Search 22 h
more* (the same run goes on: the rounds done are kept, then the final check runs
again; on a keep a line under it says *Searching longer can find a better
combination. It does not make this answer firmer; for that, hold back more
cases.*; on a study with a schedule *Search 18 min more in the next window (Sat 00:00)*, which waits for
that window, and a smaller *Search now instead*; neither while the campaign is
armed or a new campaign waits to start a fresh run, and both are disabled from
the first click until the app answers), *Start a new study from this*, *Compare
with…*.

Every figure for a combination is written as the report writes it: one
decimal and the measure's own direction, never *better* — a dot's card reads
*7.5 % lower (not checked)*. Once the final check has decided, the combination
it checked says the decision (*Combination 17 · final check: keep*), and no
other carries a judgement.

### Combinations

![Combinations: a row per combination, with its measures and settings](app/combinations-light.png)

A row per combination (a bake-off has no search, so no such tab), with its state
and *Why it stopped* in one sentence:

| State | Means |
|---|---|
| *Running* | being tried now |
| *Full look* | finished on every study case |
| *Quick look only* | stopped after a few cases: others were ahead, or the run ended |
| *Failed* | its runs did not finish (one that worked on its retry is not failed) |
| *Left out* | broke a rule, the same as another, could not be tried, or the run stopped before it was measured |
| *Best so far* | the strip's combination, while the run goes |
| *Final check: use it*, *Final check: keep*, … | the one the final check checked, with its decision; no other row has one |

Then the goal's change as a bar around today (hollow: on fewer cases than all),
every other measure, and every setting, tinted where it is not today's; today's
value stands under the column's name. A code study has one column instead of the
settings: the lines added and removed. A measure on fewer cases than all is
muted, and its tooltip says today's on those very cases.

- **Order.** By the goal: full looks first, then quick looks and what runs, then
  what failed or was left out, each best first (the line under the table says
  *full looks first* only where it shows others too). A press on a column's name
  sorts by it, a second press turns it round. 25 rows a page.
- **Filter.** The chips show one state; under *Failed* and *Left out* a second row
  of chips shows one reason. *+ Filter* adds a condition on a measure or a
  setting (*above*, *below*, *equal to*, *one of*; on the goal *at least* and *at
  most* so many percent lower or higher; the one *See them* sets is said short, as
  *at least 3.4 % lower*, and kept whole); several must all hold. The (i) beside
  *All* says what it counts, and what the strip's *combinations tried* does.
- **Columns** chooses which are shown, or *Only settings changed on this page*;
  *Only changes* puts a dot where a setting is as today. A line under the table
  says how many settings are further right.
- **Find a number** opens a combination wherever it is, and is empty again for
  the next.
- **Select** up to two with the tick boxes of the *Compare* column (a third
  lets the first go). They stay selected (*2 selected: 87 and 19*; on a phone on
  top, *Selected stay on top*), are ringed in every plot (in a code study marked
  in Code), and *Compare the two* puts them side by side. *Pick* means only a
  point of a trade-off checked on the held-back cases (the Trade-off tab).
- **Save as .csv** has every combination, whatever the filter shows, and opens in
  Excel with a double-click.

![Combinations of a study of 20 settings and 500 combinations, dark](app/combinations-big-dark.png)

While the run goes the table follows it and keeps your order, filter, page, ticks
and place. The address keeps the state, the reason, the order and the
combination that is open. Other places lead here: *See them*, *Which*, and the
reasons of *What went wrong*.

### One combination, and two side by side

![One combination in the drawer: case by case, and what it changed](app/combination-light.png)

A press on a row, *Details* on a dot's card, or a picked number opens one
combination in full, in a drawer: its state with its figure or its reason; the
combination it *came from*; *Case by case*, one cell per study case in the
study's order, and the cases one by one (open where there are at most twelve); *What it changed*, today → this one on
the range tried, and what is as today (a repeat names the one it is the same
as); and what its failed runs printed and how each was started. *Compare with
another* asks for a number. *Save its settings file* saves the file of its
values (where the run has a settings file). The drawer stays open and up to date
while the run goes and when it ends.

**Two side by side**: in how many settings they differ; every measure, and each
setting that differs, with the one (a dot), the other (a ring) and today (a
line) on one axis, and the values; the settings that are the same in both, and
the cases of both, on a press. Two that ran on different cases have a today
each, and a line says so. *Compare with today instead* puts the starting point
in the place of the second, and back. Orange marks only the one the final check
says to use. In a code study the changes stand side by side, each with *Show the
change*. Closing it leaves the table, what is picked and the focus as they were.

### Settings and Cases

**Settings** has one panel per tuned setting: the value tried across, the result
up, today's value dashed and, shaded, the stretch of values of tries over 1 % ahead of
today (not checked). The settings that moved the result most come first; *Show
all* has those after the sixth.

**Cases** has a row per study case, a dot per try, and in how many full looks it
was ahead of today there (*ahead*, never *better*: these are not checked), and
names the hardest case. The checked combination and those picked are lines
through the cases. A dot says what the row of its combination does: filled a
full look, hollow not one, a cross left out. Each case's group stands as a small
badge before its name: for a run per kind of case, the group the run gave it;
for any other run, the case's group in `groups.json` (from `study groups` or the
tags), when there is one. A held-back case's group is the one the rule gives it,
not the one its features are nearest: the groups are made from the cases to
learn from alone, and the final check then checks the rule a planner will use.
On a phone, where the plot has no width to spare, the badges show only when the
rows are of more than one group.

### The run

![The run: the set-up, how it ran, what went wrong, what it cost, the files](app/the-run-light.png)

| Card | Says |
|---|---|
| *The set-up* | the starting point, the goal, what *decides* (the rule, before the final check too), the rules, the cases (*which* lists them), the times, the application and the harness as the run recorded them (what an older run did not record is left out), and what is tuned, today's value on the range tried |
| *How it ran* | *As planned*, or the verdict's own sentence on how much of the plan ran and why; rounds and combinations of the plan; the run to scale in time; the final check in a line; *Check again with … runs per case* where it is offered. The search's best is said as past (*The search's best was … The final check's verdict is the answer on the cases the search never saw.*, or *It was not checked …*) |
| *What went wrong* | each reason with its runs, its combinations (a press shows them in Combinations) and *What to do about it*; the runs of the final check that failed, and the starting point's. *Nothing went wrong* only when none of these is there |
| *What it cost* | the time (*16 h 36 min of 18 h, final check included* when the check was run), the AI's spend, the search's runs |
| *Files* | of a finished run: *Settings to use*, or *Settings to keep* with today's first and what was found as *not recommended*; *Copy a summary*; *Open the report* (every number on one page, to read or send as `report.html`: it leads with the verdict's line and advice; the search's figure comes after it, on the cases the search learned from, not checked); the harness's files (the settings, as flags, the data changes, the changed requests; where a study that is not *use* found a change, behind the words *Found, not recommended:*) and, apart from them, a run per kind of case's own two files (each kind's answer, and the rule), the report and the study itself as one zip |
| *Figures* | the held-back cases, the cases it learned from and every measure, in folded tables |

*As planned* stands only when the run is done and was checked, was not
continued, ran exactly its planned rounds, and nothing is said of how it ran or
of saved time. While the run goes the same cards say what ran so far.

### Trade-off

Where a person sees the curve and picks a point of it. It stands on a study
whose goal trades two or three measures (`goal.measures`) or has two or more
goals in order of importance, and on no other. It draws the run's trade-off
document (`runs/<id>/tradeoff.json`, written when the search ends) and works out
nothing itself:

- **The curve's sentence** on top, *Each point is a combination no other beats
  on every measure. Moving along it trades one measure for another.*, and the
  document's notes (how many combinations were tried, measured on every case and are on the curve (one line), whether the
  noise was counted, how the search ended).
- **One chart** of the points, a measure across and one up, each in % against
  the starting point, as the search found it (not checked). With three measures
  a switch picks which two, and the third is the dots' colour. The starting
  point is a point like any other, named *Starting point*.
- **The table** of the points on the curve (cards on a phone): its number in the
  Combinations table, its round, what differs from the starting point, every
  measure, a note (why it is suggested: *lowest cost*, *the bend*; off the curve,
  the limit it breaks or what beats it) and *Picked*: this run's picks of it with
  their answers (*pick 2: Use*). Sorted by any measure; the points off the curve
  on request; those without full-case data apart, with no figure. Where the
  points carry a measure the goal does not trade, the line above the table says
  which the curve is on and that the others are shown, not traded (*The curve
  is on total cost and items picked; waiting time is shown, not traded.*).
- **Picking.** *Pick this point*, on a row, a card or a dot, stands only where
  a point can be picked now (`can_pick`): never on the starting point, a point
  without full-case data, one that broke a limit or one without a gain of every
  measure, and where none can be, the tab says why in the
  server's sentence (`why_not`: too few held-back cases, a pick still being
  checked, the three picks used, ...). It opens a panel under the table with what
  the check would ask (*Pick 1 of 3: …*): a role per measure (*must improve*,
  *may worsen by up to* a share or an amount, *only shown*), pre-filled as `study pick`
  fills them; where the points carry other measures, it says that the check
  judges only these and names the others (*The check judges only these
  measures; waiting time is not part of it.*). *Check this pick on the held-back cases* starts its check, which
  the strip then follows. A pick cannot be undone; one refused
  (another session picked first, say) says why, and the tab shows the picks as
  they are now.
- **Other goals.** When `study rerank` re-ranked the run under another goal, a
  *Goal* list shows those curves too, read-only, under *A pick is checked under
  the study's own goal; to pick under this one, use evolvekit study pick --goal
  FILE.*

While the run's first search goes the tab says *The trade-off is drawn when the
search ends.*; while a pick is checked the curve stays. A run that searches
again (more time, a resume) removes its curve when that search begins, and the
tab says *The trade-off is drawn when the search ends.* again until it ends. A
run without a curve (stopped before its search ended, its file torn, an older
run, a run of goals in order that was not searched as a trade-off, whose
sentence gives the reason) says why in one sentence, and the rest of the page
is as always.

### AI

A place kept for what is designed next; it says so in one sentence. It stands
on a study with AI help, and on no other.

### On a phone

*Ends* stands on top of the figures and *Best so far* under the timeline; the
tabs scroll sideways; drawers fill the screen. On every tab but Overview a
decided strip is its word and the verdict's two figures, and *The answer* opens
Overview. In Combinations each combination is a card (its settings that are not
today's, as *today → value*; *Only changes* leaves out its line of measures),
*Sort* and *Filter* are sheets, *Show 25 more* adds to the list, and what is
picked stays on top of it, with a tray at the bottom (*Compare*).

| While it runs | With an answer | Combinations |
|---|---|---|
| ![The Study page on a phone while the study runs, dark](app/phone-running-dark.png) | ![The Study page on a phone with an answer](app/phone-use-light.png) | ![Combinations on a phone: a card per combination](app/phone-combinations-light.png) |

### Past runs, and a newer run

*Past runs* lists every run of the study with its verdict, newest first, with
*Compare two runs*. When the latest run does not say use and an earlier run of
the study did, the Study page (on the latest run's page, directly under the
strip), Home's card and `study status` add one line: *An earlier run (<id>) says
use: <its verdict line>*. A run `study pr` made a branch for says so in its header and in `study status`:
*Branch <name> pushed to <remote>*, or *made, not pushed* (from
`runs/<id>/pr.json`).

The page keeps up with the study while it is open: a run started elsewhere (a
bake-off from the terminal) is shown within seconds, when the page showed the
newest run, and *Past runs* follows every run that starts or ends. The app runs
one study at a time. A study started while another runs waits its turn and
starts by itself; a run that was continued after it died says *Searching again*
and goes on with the rounds it had left. The tab's title says when a study is
done.

### A run per kind of case

A run per kind of case (`per_group: true`, see *Settings per kind of
case* in the reference's [Studies over time](reference.md#studies-over-time)) has one search and one final check per group. While it goes the
strip is of the kind that is shown; done, it says the run's own verdict line and
advice (*Per kind of case: not every group is shown to beat today's settings
(large: keep).*). First on Overview, **Per kind of
case** lists each group — its verdict mark, its name, its cases to learn
from and held back, and its own verdict line, word for word — and then
*Which cases get which settings*, the sentences of `rule.md`. A kind whose
answer is *use* by its own chance reads *Its answer is read once every kind of
case is checked.* until all are done; the kinds are then judged together, and
one that fails says *Not proven on 3 held-back cases with 3 kinds of case
compared*. A kind with fewer than two held-back cases was joined to the
nearest kind before the run, and `rule.md` names its tag with the kind that
took it (*tagged large or small*).

Over the tabs, one chip per group picks which group's combinations, cases,
settings and times they show (while the run goes, the group it is on, marked
*running*, else the first); a kind that is done, or has not begun, says so, and
a drawer closes when another kind is shown. Each card of The run names its group,
*Settings to use* or *to keep* is then that group's, by its own
verdict, and the downloads add
`settings_by_group.json` and `rule.md`. *Ends* is the whole run's, and the header
says only when the run started. While the run goes, its card on Home
and in *Past runs* says which group it is on (*running · group 2 of 3
(large) · round 1 of 4 · 9 min left*).

Such a run offers no *Continue*,
*Carry on* or *Check with more runs*: it cannot yet go on, and starts again
instead — stopped, its strip says *A run per kind of case cannot carry on
yet: start the study again.* with *Start it again*; stopped or failed, the
views show the group it stopped in. *Open the report* and *Copy a summary*
lead with the run's own line and advice and each group's own line; what
follows is the shown group's, and says so (*The final check of small*,
*Final check (small): …*). A run per kind of case is never one side of a
compare: the page, *Past runs* and Home offer none, and `/api/compare`
answers 409 *a run tuned per kind of case is compared group by group on its
own page*.

### Code studies

In a code study a combination is a change to the source. Its card's last
line says how big it is — *+3 −1 lines in solver.py*, or *No change: today's
code* for the starting point — and *Details* shows the change itself under
*What it changed*: the diff as it is, in monospace, added lines on a green
tint and removed ones on a red one. **Code** stands in place of
Settings: the combinations' changes, the best first and then the newest, each
with *Details*; it shows 30, then says *N older not shown.*
The page speaks of code throughout: *What changes* shows the source
against today's code (*HEAD (e973d92)* → *+18 −9 lines in solver.py*) with
*Show the change*, and *Files* says *Code to keep* or *The code change to use*. The verdict's answer for a code study
speaks of the code (*Keep today's code …*), and the change is taken away
from the command line: `study export SLUG --diff` writes it as a patch, and
`study pr SLUG` makes a branch and a pull request of it (only with `--yes`;
see the reference's [Code studies](reference.md#code-studies)).

### Compare

![Compare](app/compare-light.png)

**Compare** puts two studies, or two runs of one, side by side, rows aligned
by label: the goal, the answer, the likely range, the held-back cases they
share (one dot per side on one axis), what changed and the set-up. Two
studies with different goals are shown, but not ranked; a side without a
final check says its number may not hold on new cases.

**Compare branches.** A code study's Study page offers *Compare branches*
whenever no run is live (in the strip of a run that stopped or failed, under
*What next* of one that is done), and Set up
offers it beside *Start* before the study's first run: a drawer that takes the names of your own
branches (or tags, or commits), one per line, and checks each against the
starting point on the held-back cases, with no search and no AI — as
`study bakeoff SLUG --ref A --ref B` does. Only the open files may differ: a
branch that changes another file, or whose change does not apply on the
starting commit, is refused with a sentence saying what to do. While it runs the
strip says *Comparing branches*; done, it lists each branch's own line under the
verdict (a branch whose every run gave today's result says *No difference in any
run* and has no band). *See the branches side by side* opens the Compare page for it: the
starting point's column (*Today's code*), then one column per branch with its
commit, its mark, its own verdict line word for word, under it each
held-back case's change (the mean of the paired runs, *4.1 % lower* or *the
same*; none for a branch at the starting commit) and its likely range,
and the rule each was judged by. The headline is the run's own verdict: the
branch with the largest gain among those that pass the rule, named as one of
the branches compared, with *Chosen among k branches: it passed the stricter
check for choosing among k, but the figures are this branch's own, and picking
the best of k tends to overstate them.* when two or more branches could pass (a branch that
passes on its own but not once the branches are compared is *keep*: *Not
proven on 4 held-back cases with 3 branches compared*), or *None of the 2 branches is shown to beat the
starting point.*, and today's code stays.

## The assistant

**Pepper** floats over every page, in the phase of the study on screen.
Click it for an update; right-click it (or Shift+F10, or a long press on a
phone) for its menu: *Ask a question…*, *What's happening now?*, *Move to the
corner*, *Hide until it ends*. It can be dragged anywhere.

*Ask a question…* docks **Ask Pepper** on the right of every page (full
screen on a phone). It takes requests and questions in your own words about
the study on screen, and it sees that screen: the plan's words, a test run's
failures, and on the Study page the run's verdict and its numbers per case.
Ask a question — "why is this not proven?" — and it answers in a few plain
sentences, with the numbers. Ask for a change — "count late deliveries to
frozen customers", "try cheaper vans and dearer trucks; trucks must stay
dearer" — and it answers with proposals as cards: a setting to tune, a
measure, a data change, a rule, a goal, a limit. Each card says it is a
proposal: nothing changes until you press *Apply*. *Edit* opens the card's
fields on the card, and *Apply* then checks what you wrote exactly as it
checked the model's, with the reason on the card when it fails. An answer with
several cards has *Apply all*: the measures go in first, so a goal or a limit
may name a measure proposed in the same answer; a card that fails is left out
with its reason, and the others still go in.

The conversation is kept with the study, and so is the fate of every card:
reopen the study and each proposal still says whether it was applied,
dismissed or is still waiting, and the model is told which of its proposals
were taken when it is asked again. While it thinks — up to a minute, since
every proposal is tried on the smallest case first — you may move to another
screen (the drawer picks the answer up there) or press *Cancel*, which throws
the answer away. When the model gives no answer, the chat says why, keeps
saying it after a reload, and offers *Ask again*; *Test* in
Settings asks the model a one-line question to show that the key and the
model work.

Every proposal is checked on the preview case first: a measure must return a
number, a data change must select rows, a rule must hold at the starting
values. What fails goes back to the model with the reason, at most twice;
after that the card says honestly that it could not be expressed.

**What it sees:** the names, types and units of the tables, the harness's
settings and measures, the study so far, and summaries of the preview case —
how many rows, the smallest, average and largest numbers, and the values of
columns the harness marks as categories (tags, vehicle classes). **Never** a
row, a name, an address or a coordinate.

**Keys and cost:** Settings offers four services: OpenRouter or Azure OpenAI
with a key (kept in the library's `.env`, never shown again), or Claude Code
or GitHub Copilot CLI on this computer, which use their own sign-in. For
Copilot CLI (enterprise accounts too) run `copilot` once in a terminal and
type `/login`; *Test* then says that Copilot CLI works, that it is not signed
in, or that the organisation's Copilot policy blocks it. Copilot counts
requests in your plan rather than dollars, and the app shows them that way. A key you change or remove there counts from the next question, with
no restart. The default model costs a few cents an answer. The cost shown
under every answer is real: what OpenRouter reports, or what the price table
says for the model (Settings › Models › Prices, where you can add a model's
price per million tokens in and out). For a model with neither, the answer
says the cost is *not known* rather than showing a made-up figure, and the
study's total counts only the answers whose cost is known. Without a key the
assistant says so, and templates, the forms and the SQL box still do
everything it does.

## When something is wrong

| You see | Do |
|---|---|
| *Python 3.13, no pyvrp* for every Python found | install PyVRP into a Python (`pip install pyvrp`), or point the study at the one where it is |
| *… was already built in* after installing a `.zip` | nothing to do: that harness was there already |
| a case *cannot be read* | open it: it is not a request the harness knows, or it is damaged; remove it |
| *… is thin* under the plan | take one of the fixes it offers, or accept that the search may miss the best |
| *fewer than 3 rounds* | press one of the plan's buttons (*Give each case 19 s*, *Allow 30 minutes*): each sets its value and works the plan out again; or take the other way out it names |
| *The search did not run: …* | the time or a limit ended the run before its first round, so nothing was searched or compared: *Search … more* gives the search its time |
| *Not proven on … held-back cases* | keep what you use now, or press *Check with more runs* (offered once; not when the cases set the answer); for a firmer answer, a new study that holds back more cases |
| *Keep today's settings* and you have time | *Search … more*: the search goes on from its best, and the check runs again; it may find a better combination, but it does not make the answer firmer: for that, hold back more cases |
| *the starting point breaks a guardrail* | the guardrail is stricter than today's plans: loosen it, or give the application more time per case |
| *No sign of life* | see [When nothing moves](#when-nothing-moves): *Stop it and continue where it stopped*, or *Keep waiting* |
| *Stopped without finishing* (a restart of the computer, say) | *Continue where it stopped*: the run goes on from its last round |
| *Stopped by an error* | the message says why; fix that, then *Start it again* |

## For developers

The page uses nothing but a JSON API (`evolvekit/app/api.py`), so a server
can take the app's place later. Every request to it, and to a run's dashboard,
carries the key of this launch — the `token` in the address the app printed —
in an `X-Evolvekit-Token` header or a `?token=` query; without it the answer
is 403, sent before the body is read. The routes: `/api/home` (with
`clock: {line}` while a rehearsal clock is on; a draft's card has `missing`,
the first thing Set up lacks as `{"step", "key", "text"}`, or `null`),
`/api/harnesses/{id}` (its `learned`: per setting `tuned_in`, `importance`,
`importance_n`, `importance_of`, `importance_p`, `winners`, `direction` and
`leaned` — `importance_of` the studies with a strength on at least five
combinations, `importance_p` their permutation p's (the status document's
`importance.p`, from `importance.shuffles`, 999, shuffles of child-minus-parent
changes among siblings, children of one parent in one round) combined
by Fisher's rule (an item without one counts as 1), and `importance` their
mean |ρ| over `importance_n` of them only when `importance_p` is under 0.1,
else `null` with `importance_n` 0 — `leaned` the median of the
settings studies' search-best values — the lower middle for a whole number,
the most common value of a choice, `null` on a tie or with none; a study
whose search did not run is listed in `studies` with `not_run: true` and
counts in none of these, nor does a study that trades measures, of which no
one combination is the result), `POST /api/shutdown` (what
`evolvekit app stop` sends: it answers `{"stopping": true}` and the app ends
cleanly), `/api/settings`,
`/api/harnesses`, `POST /api/detect?study=` (looks for installed copies of the
application: it searches the machine, so it is not a `GET`), `/api/studies/{name}` and its `application`, `cases`,
`import`, `samples`, `split`, `inputs`, `preview`, `kpis/try`, `choices`,
`assistant` (a `POST` with `{message, screen, run}` answers at once with a
`turn` that is thinking; `GET …/assistant?turn=` is polled until it is done
or cancelled, and `GET …/assistant` is the whole conversation with the cards'
fates folded in), `assistant/cancel`, `assistant/cards` (what became of a
card: `{turn, index, state}`), `cards` (`{card}` adds one and refuses it
with the reason; `{cards: [...], turn}` adds a whole answer in the right
order and answers with every card's `ok` and `problem`, recording the applied
ones by their `index` in the turn), `plan`, `tune-only`, `test-run`, `code`
(a `POST` with `{repo, from, brief}`: a code study's `vary.code`, answered with
`{code: {ok, message, …}, study}`), `bakeoff` (a `POST` with `{refs: [...]}`:
the branches compared with no search; 409 with the sentence when one is
refused), `start` (with
`{"resume": RUN}`: that run goes on where it stopped; while another study
runs, the run is queued and the server starts it later), `stop` (on a queued
run: it is taken out of the line), `final-check` (with `{"seeds": N}`: again,
with N runs per case; of a run that trades measures only the check of its pick
that is not finished, with the runs per case the study fixed -- `seeds` is then
a 400 -- and a 409 "no combination has been chosen yet" without one), `pick`
(a `GET ?run=&id=` is what a pick of the point `id` of the run, else the latest,
would check, and records nothing: `id`, `settings`, `goal` (its trade-off
document), `cases`, `measures`, `roles` and `prefilled` (`{measure: {"role":
"must_gain" | "may_lose" | "report", "value", "relative"}}`), `words` (each
role in a sentence: "total must improve", "items picked may worsen by up to 3 %"),
`gain_pct`, `noise_pct`, `notes` (among them, for a measure that may worsen and
that the search shows exactly unchanged on every case of the point, how much the
held-back cases can then show and that it may be only shown), `reread_of` (the pick
whose stored runs answer it), and `pick`: `{"n", "ordinal", "allowed", "finishes"}` -- the number
it is to be declared with in `picks.json`, its place among the picks that count
("pick 1 of 3"), and `finishes: true` when it finishes the run's pick whose
check is not finished: the document is then that pick's as it was declared,
with `prefilled` equal to `roles` and no `notes`. A `POST` with `{run?, id,
gain?: [measure], may_lose?: {measure: "3 %"}, report?: [measure], goal?:
"name.yaml"}` checks it (`report`: measures shown, not judged; one must still
gain, and the level stays the one of the pick's family),
launched at once: `{"run", "pick": n}`, n as planned; `goal` is a file of the
study folder, for the study's first pick only. Either is a 404 for a run or a
point that is not there, and a 409 with the sentence for any other refusal --
the starting point, a point without full-case data or that broke a limit, roles
already checked, a fourth pick, a pick not finished, `picks.json` that cannot be
read -- and for a study that runs, another study's run, or another session
that is starting a pick of the study at the same moment ("another check of this
study is being started; wait for it (evolvekit study wait <study>)": the
launch holds `<study>/picks.launching` from its question to its launch). The
process plans it again under the study's lock, so whatever changed since is
refused there: `job.json` and `picks.json` stay as they were, its only trace
is its `error:` line in `job.log`, and it puts back the `launch.json` its
launch replaced, so it counts no session and makes no run the latest; then no
pick n of that point is in `picks.json`, as `study pick --wait` checks), `continue` (`{"run": RUN, "hours": H}`: a finished
run searches on for H hours more, at most 48, then checks again; 409 while
anything runs; on a study with a schedule the time goes to its next window
instead, see below, and `{"now": true}` continues at once, as a session by
hand), `status`, `results`, `verdict`, `tries`, `tries/{combination}`,
`combinations` and `tradeoff` (`?run=&goal=`; what each holds is below), `runs` (every run
as it is now and the newest, `{runs, latest, poll_s, earlier, campaign}`
(`campaign` the scheduled study's campaign as it is now, else `null`, so the
open page follows a campaign that finishes): the open Study page asks
it again after `poll_s` seconds, 5 while a run is live and 10 when none is, so a
run started elsewhere, such as a bake-off from the terminal, or a run that
ended shows without a reload; a run is `{id, phase, started_at, finished_at,
kind, line, tone, decision}`, with `branch` what `study pr` made for it and
`per_group: true` on one per kind of case,
and `earlier` the newest earlier run that said use when the latest does not),
`download/{export}`
(`download/report?view=1` opens the report in the browser; `download/study`
is the study as a zip; `download/combinations` the combinations as a file, of a
live run too; `download/settings_json?combination=<id>` is the settings file of
that combination, `<name>-combination-<number>.json` (of a run per kind of case
`<name>-<kind>-combination-<number>.json`), written by the harness's own export, and the run's `downloads/` stay as they are: a 404 for an id the run
does not have, for one whose values it did not keep, and for a run that tunes no
settings) and `next`. On a run per kind of case, `status`, `tries`,
`tries/{combination}`, `combinations`, `results` and `download/{export}` take
`?group=<name>` and read that group's folder (without it, the group the run
is on, or stopped or failed in, else the first; a 404 for a group the run does not
have), and
`download/settings_by_group` and `download/rule` are the run's two files; a
group folder's dashboard is at `/studies/{name}/runs/{run}/groups/{folder}/dashboard/`
(the `dashboard` of `status` on such a run); and each run's dashboard at
`/studies/{name}/runs/{run}/dashboard/` (it draws the engine's status
document, `docs/reference.md` "Watching a run", whose `progress.noise` is how
much one run of a combination varies at the final stage: `stage`,
`repeatable`, `source`, and per measure `sd`, `sd_across` and `cv`, with
`runs_per_candidate`, whose `best.replicates` is how many runs at the final
stage the best's values are the mean of, and whose `progress.tradeoff` is the
curve of a study that trades measures, with the best gain on each of them and
how both grew round by round: `available`, `why`, `measures` (each `kpi`,
`says`, `direction`, `unit` and `compared`: `unit` is `%` for a measure compared
in percent, else the measure's own unit, as `tradeoff.json` words it, empty when
it has none, and in a run started before the run's description carried it), `curve`, `ids`, `best`, `series`, and `picks` once the study's `picks.json` lists one, `{"allowed", "used": [{"n", "id",
"decision", "comparison"}]}` of every pick in it (`null` when it cannot be read) -- also of those that spent none of
the held-back cases the study holds now, so `allowed` minus their number is not the picks left: how many count and are
left is the verdict's `picks` (`used`, `left`), counted by the held-back cases; `available: false` with a `why` for
any other run. There the
document's scores are all under one fixed balance, the view, so nothing says
by how much one combination improved: `improvement.pct` is `null`, `instances`
is not available, `status`'s `best.id` and `best.pct` and the results'
`learned_pct` and `best_id` are `null`, the
results' `changed` is empty, the tries' `best` is empty and no settings
are downloaded before a point is checked; after, `changed`, the downloads and
`kpis[].test` are the standing pick's. Such a run's search ends without a
final check: `final` of `status` (as of `job.json`) is `{"skipped": "no point of
the trade-off has been checked", "tradeoff": "tradeoff.json"}`, without
`tradeoff` when there is no document (it could not be written, or nothing but the
starting point ran), and `job.json`'s `search.best_id` is `null`. Once a pick of the run is checked (*Picks of a trade-off* in [reference.md](reference.md#picks-of-a-trade-off)), `final` is its standing pick, its latest *use*, else its latest finished one, with `candidate`, `confirmed`, `decision`, `seeds`, `comparison` (`confirm/pick-<n>/comparison.json`), `pick` (its `n`), `picks` (the ledger's entries of the run's finished picks), `tradeoff`, and `unfinished` (a pick's `n`) while one is not finished; a check stopped before any pick of the run was finished leaves `{"stopped": true, "pick", "tradeoff"}`. The run then has the standing pick's exports, `next` starts the new study from its settings, and its `tradeoff.json` no longer notes that no point was checked. A study whose search picks its first point itself (`pick: bend`, or goals in order searched as a trade-off of their levels: `pick: levels`, [who picks first](reference.md#who-picks-first)) has that pick checked when its search ends; when it cannot be, `final` is `{"skipped": <why, in a sentence>, "tradeoff"}` and the run is `done`, and when the first point in the goal's order equals the starting point within every tolerance it is `{"skipped": "the best point equals the starting point within the tolerances", "decision": "keep", "candidate", "tradeoff"}`, whose verdict `decision` is `keep` with no figures. Such a run's `goal` has `says` and `label` in the levels' order ("total, then items picked"), and its plan says "a final check of the point picked on N held-back cases" and has the notes of any final check; the plan of `GET /api/studies/<slug>/plan` of a study that would trade measures if it ran now has `pick`, who picks first (`wait`, `bend` or `levels`). `job.json` also has `search_finished_at`, when the search ended, and while a pick is checked `check` has `label` (`pick-<n>`) and `pick` (its `n`) beside `seeds`. The study keeps its picks in `picks.json` and its lock in `picks.lock`; a pick's comparison is in `confirm/pick-<n>/`, and the starting point's runs that its picks share in `confirm/picks/cache/`. Its plan has
the same numbers as any other's and other words: the final check's time is kept
for checking a point you pick, and no point is checked yet, so `notes` (the plan's, the
study's and `status`'s) are empty. `status` then says "Finished: pick a point to
check it on the held-back cases." while a point of it can be picked and none is
checked ("Finished: no point has been checked." while none can be), "Finished."
once a pick of the run is, and "Checking pick 1 of 3 on the held-back cases."
while one is checked (its `time.left_s` counts twice the plan's `final_check_s`
from the pick's start; the card says "running · checking pick 1 of 3"); its
`best.line` how many combinations are on the curve and how
far each measure goes along it on the cases learned from, and "No point has been
checked." until one of the run is ("Nothing on the trade-off yet." before there
is one; the starting point is not counted), its `series` is empty, and its
`gated_line` says
of a combination that loses more than an `at_worst` that it *gave up too much on*
that measure, never that it broke a rule. Its `status` also has `picks`,
the verdict's (below), and `can_pick`: `true` when a point of the run can be
picked now (no pick of the study is unfinished, `picks.json` can be read, no
check goes, the run is done, stopped or failed with its search ended and a
trade-off document, fewer than three picks are used, and at least two held-back
cases of different content), with a run of project 2 included. `can_check` is
`true` only while a pick of the run is not finished and no process has the run
(`final-check` then finishes it, as `study pick` of the same point does),
and `can_resume` and `can_continue` are then `false`: that check is finished
first (they are `false` too while `picks.json` cannot be read). Whether a pick of
the run is checked is `job.json`'s word (`final.pick` and its comparison), so
the status, the card, the results (whose `final.roles` are the comparison's) and
the report say it also while `picks.json` cannot be read. Its time used
(`time.used_s`, the verdict's `elapsed_s`, the results' `context.took`) is the
search, from `started_at` to `search_finished_at` (of a search resumed or
continued, its sessions' own active seconds), plus the active seconds of its
picks' checks (`active_s`, each once, also of a check that died), not the days
between.
A run stopped while a later pick was checked keeps its standing pick's answer:
its `status` and its card have `pick_stopped`, `{"standing", "unfinished",
"decision"}` (the two picks by their place among the picks that count, and the
standing pick's decision; the status adds its `line`), the status says "Stopped
while checking pick 2: the answer stays pick 1's." and the card "stopped · the
check of pick 2 is not finished · pick 1 stands: use"; `final-check` finishes
that check (`can_check`). A side of `compare` that is a pick also has the
pick's own range, `bound_pct`, `range_pct`, `range_name`, `tied` and `by_signs`,
the verdict's: the page draws that range under its name, and says why there is
none ("No range: read by the signs of its held-back cases.").
A finished card of such a run has `picks_left` (`null` when `picks.json` cannot
be read), and once a pick of it is checked `pick` and the line "finished ·
probably better on the terms you set (pick 1)", "finished · not proven on the
held-back cases (pick 1)" or "finished · worse on the held-back cases (pick 1)";
`results`' `final` has `roles` (the standing pick's, else `null`), `pick` and
`picks`, and no `recheck`: a pick is not checked again. A side of `compare`
whose answer is a pick's check (by `numbers_from.role` or `pick`) has, in
`final`, also `chance_words`, `numbers_from`, `failed_more`, `pick` and `picks`,
the verdict's; the Study and Compare pages caption a pick's chance with
`chance_words` said of the measure the answer is read on and by its role ("Least
sure measure: cost, 98.9 % chance that it loses no more than allowed", or "… that
it gains"; the chance at the comparison's own level), never with the 95 % words of a one-measure check, and
Compare heads such a side with the pick's place and its decision ("Pick 2 of 3:
Use"; "The pick: Use" when `picks` cannot say its place), never one measure's
figure. Each pick's range is of the measure it is read on
(`numbers_from.kpi`): where a side is a pick and the two are not read on the
same measure, Compare puts no range against the other (no "A did better", no
"About the same"); it says each side's answer and "Each pick is read on its own
measure: read each side below." A card's "(pick 1)" and every other sentence name a pick by its
place among the picks that count (`ordinal`); `pick` and `n` are keys. While a pick is
checked, the tries' `check` is read from its own folder and has no chance: the
objective alone is none of its answer. `goal`, wherever it is (`status`,
`results`, a card's facts, a side of `compare`), has `tradeoff: true`, a key no
other study's has: `says` and `label` then name all the measures and `direction`
is the first one's alone, so it is never said with them; `status` and `results`
also have `first`, the first measure's words, for a figure that is of it alone
(a try's). A card that shows how far the run got has `tradeoff_says` ("5
combinations on the trade-off") in place of `best_says`, and `compare`'s
`same_goal` asks for the same measures, each the same way, in any order. `run_started` of such a
run has its `measures`, with their words (`says`, `unit`). While `work/balance.json` is held
open by another program the document has no scores and its `errors` say so,
`status`'s `best.line` says it, and the app asks again at the next look). Managing studies: `DELETE
/api/studies/{name}` moves one to the trash (409 while it runs or waits) and
`POST /api/trash/{entry}/restore` brings it back; `POST
/api/studies/{name}/duplicate` with `{name}` copies the setup and the cases;
a `PATCH` with `{"archived": true}` shelves it; `POST /api/studies` with a
zip body imports a study (refused without `study.yaml`, or with a member
outside its folder); `POST …/cases/{name}/restore` brings a removed case
back; `GET /api/compare?a=<name>[/<run>]&b=<name>[/<run>]` is two runs side
by side. A run is `python -m evolvekit.app.job STUDY RUN`, started so that it
outlives the app; the check of a pick is `… STUDY RUN --pick ID [--gain M]…
[--may-lose M=3%]… [--goal FILE]`, and a pick whose check is not finished is
finished by `… --pick ID --finish N` (refused when pick N is not waiting any
more) or, from the app's final check, `… --check`.

**`status`** says where a run is, what is happening now, what is kept and how
it ran (`jobs.status`, `evolvekit/app/progress.py`), so that a page calculates
nothing. Every key but `group` is
there on every run; one that cannot be filled is `null` (a list: empty).
Seconds are *active* seconds since the run's first event: the time between
sessions is left out, and the final check's seconds follow the search's (an
earlier check that had its answer, or that more search followed, left out).
Clocks are local, with an English weekday.

| Key | Holds |
|---|---|
| `run`, `phase` | the run, and where its job is (`queued`, `starting`, `search`, `check`, `done`, `stopped`, `failed`) |
| `sentence`, `now` | that in a sentence (*Waiting for '…' to finish.*), and what runs now (*Round 6: 12 combinations on 4 cases, 58 of 144 runs done.*); `now` is `""` when nothing does |
| `error` | why it failed, whole; else `null` |
| `goal` | `{kpi, says, label, direction}` of the first goal; `says` is the label as it stands in a sentence |
| `rounds.done`, `rounds.planned` | the finished rounds (the starting point not counted) and the plan's |
| `time.used`, `time.hours` | `time.used_s` in words, and the hours the run was given (its continuation's, on a run that was continued) |
| `best.pct`, `best.id`, `best.says` | the best so far as `study status` says it: the figure, positive when better, its combination, and in words such as *6.1 % lower tour length* (`null` until it gains) |
| `best.verdict`, `best.line` | the status document's word for it (`improvement.verdict`), and a sentence (*The search's best was …* on a finished run) |
| `best.levels`, `best.levels_verdict` | with goals in order of importance, the status document's `progress.levels`; else `null` |
| `series` | `[[elapsed_s, improvement_pct]]`, the status document's series |
| `pace` | after the first round, when the pace so far buys fewer rounds than planned: `{rounds, planned, line}`; else `null` |
| `writing` | while the AI writes a round's changes, `{done, planned}` of them; else `null` |
| `notes` | sentences to hear besides the plan: too few held-back cases |
| `failures` | the search's failed runs by message, `{count, stage, message, todo}` |
| `gated`, `gated_line` | how many combinations broke a rule, and that in a sentence (`""` for none) |
| `busy_line` | that other programs kept the computer busy; else `""` |
| `final`, `bakeoff` | as `job.json` has them: what became of the final check; a bake-off's branches |
| `bakeoff_refs` | the branches a bake-off compares, by name; `null` on any other run |
| `can_check`, `can_resume`, `can_continue` | whether the final check can run, the search go on where it stopped, the run be given more time; all `false` on a run per kind of case |
| `dashboard` | the address of the run's dashboard |
| `group` | on a run per kind of case only: `{name, index, count, order, current, phase, cases}` of the group shown (`current` is the one the run is on, `phase` the group's own, `cases` its `{training, test}` counts; `name` is `null` before any has begun) |
|---|---|
| `rounds.current` | the round in progress while it searches (0 is the starting point), else `null` |
| `time.started`, `time.ended` | when the run started and ended in words, *Mon 20:00*, with the date when it is more than six days ago (*Mon 24 Nov 20:00*); `ended` is `null` while it is live |
| `stopping` | `true` while a stop request is out for a live run: it was asked to stop and has not ended yet (on a run per kind of case, the run's) |
| `continued` | `true` on a run that was given more time (*Continue*), from then on: its rounds and hours are not its plan's alone. `job.json` keeps the hours of the last continuation only, so no key says the hours it was allowed in all |
| `time.now_s`, `time.started_at`, `time.ended_at` | where *now* is on the timeline (on a run that ended, its end); when the run started and ended (ISO; `ended_at` is `null` while it is live, and the last report of a run whose process died) |
| `rule` | the rule that decides in its own sentence, the results' `final.rule`, before the final check too (*Use when the chance of a gain is at least 95 %.*; of a run decided by the rule of before, that one; on a run per kind of case the run's, as its verdict document says it); `null` when no case is held back. A study that trades measures has none (`null`) until a pick of it is checked; then it is the standing pick's (*Use when every judged measure passes: …*) |
| `rule_note` | what the chance in `rule` is of, in one sentence (`verdict.rule_note`): *The chance of a gain is how likely the final check's runs make it that the new settings have lower tour length than today's.* (with the goal's direction and label; *the change* and *today's code* on a code study, *the changed data* when only data is tuned, *the new settings and data* with both); with goals in order of importance and on a bake-off *… make a gain by the rule's measure.*; of a study that trades measures what a pick's chance is (the verdict's `chance_is`: *The chance is how sure the check is, from the held-back cases, that a judged measure gains, or loses no more than allowed; the smallest one decides.*); `null` when `rule` is |
| `stage` | `{kind, runs_done, runs_planned, combinations, cases, typical_run_s, workers}`; `kind` is `round` (the open stage of the round) or `check` (the final check: the combinations compared, the starting point not counted; a run counts once, however often it was tried), `null` when neither runs |
| `life` | `{note, state, last_event_at, quiet_s, heartbeat_interval_s, typical_run_s, longest, over_limit_s, over_limit_of_s, words, last_s, silent_s, ended, why}`, of the search, or of the final check while it runs. `note` is `ok`, `quiet`, `silent` or `gone` (`status.life_note`, `docs/reference.md`): `gone` when the run's process is, `ok` on a run that was stopped, finished, or failed with a message of its own. `words` is the life line: *last run done 40 s ago*, *quiet for 6 min*, *last report 02:56* (*last report Tue 02:56* on another day), empty before a session's first run. `last_s` is the last report on the timeline; `silent_s` the seconds since it, only while `silent`; `ended` its weekday and time (*Tue 02:56*), only when `gone`; `why`, of a run whose process is gone, that in a sentence (*The run's process ended without finishing: it was ended from outside, or the computer restarted.*; `error` adds the last line it wrote), else `null`. The last report is the last heartbeat or event; of a run far past its limit whose process still beats, the last event. On a run per kind of case `note` is the run's, while `words`, `ended` and `last_s` are those of the group shown |
| `eta` | the run's one end, the final check counted (a study that trades measures plans none: it ends after its search, its check being of a point someone picks later, unless its search picks its first point itself, `pick: bend` or `pick: levels`, whose check is then counted as the final check, but not by a run that has a pick already): `{at, words, spread_s, at_s, from_s, to_s, basis, basis_words}`. `at` is the moment (ISO), `words` its weekday and time (*Tue 13:50*). `spread_s`, give or take, is the half-width in seconds of the range the end is expected in; `null` until two rounds have finished (the starting point not counted), and then a page says *about*. `at_s`, `from_s` and `to_s` are the end and that range on the timeline's seconds (never beginning before now; `from_s` and `to_s` are `null` without a range). `basis` is what it is based on, in words `basis_words`: `plan` (no round has finished: the plan's own round and final check), `rounds` (the measured rounds), `check` (during the final check: its runs left at a typical run), `window` (a campaign's window ends before the search does; no range). The words end with *The timeline shows the rounds expected by then.* while a search's timeline lists fewer rounds than planned. The search is expected to run on as its own time rule lets it, with rounds as long as the median so far, and to settle at the earliest when its rule could (not when a person set the rounds, nor in a continuation); the final check may add runs while its answer is open and the study's hours pay for them. `at` counts the rounds halfway between the fewest and the most the search may run, then the check's first read and half of what it may add: the range reaches from the fewest rounds and no run added to the most and all of them, and further by how much the rounds' and the check's lengths vary. `progress.py` gives the formula and how often it held, which `benchmarks/eta_replay.py` checks on recorded runs. On a run per kind of case it is the whole run's end (the planned hours of the kinds not begun are added, and there is no range), so `at_s` lies beyond the last segment of the kind's own timeline, and it is `null` on a kind that has ended while another runs. Every value is `null` on a run that is not live, is `silent` or `gone` (`life.note`), or whose plan says no time |
| `time.left_s`, `time.left`, `time.finish_at` | what is left until `eta.at`, in seconds and in words, and its local clock time (`13:50`): one calculation, which Home's card and `study status` say too. Without an end `left_s` and `finish_at` are `null` and `left` is `""`; `left` is `null` too while the run is `silent` or `gone` |
| `time.used_s` | the seconds since the run, or its continuation, started; of a resumed search and of a run whose process died, the seconds it ran |
| `in_flight` | the runs going, the longest first: `{combination, n, case, running_s, timeout_s}`; `combination` and `n` are `null` for the starting point. The final check's own while it runs |
| `runs` | `{total, finished, failed, reasons}` of the search; `reasons` is `combinations.reasons`, whose `runs` add up to `failed`: `{key, label, kind, state, words, todo, runs, combinations, ids}`. `key` is stable and fits an address (its kind, such as `time` or `twin`; an error's `error-` and a short code made from its message, so two errors with different messages differ), `label` says it in up to three words (*Out of time*, *Broke a rule*, *Same as another*, *Run stopped*, *Ended with error*, *Could not try* for an error that kept it from being run, *Worked on retry*), and `ids` are its combinations, `{id, n}` in the table's order: the rows of `combinations` whose `reason` is the key, `combinations` of them. `todo` says what a person can do about it, empty where there is nothing to say; of one that could not be tried, *Nothing to do: the search went on without it.* A quick look is no reason |
| `timeline` | `{round, start_s, end_s, state, runs_done, runs_planned}` per round, 0 the starting point, then `{check: true, start_s, …}`, the final check; `state` is `done`, `running`, `planned` or `cut` (the run ended in it). A running round has its stage's runs, a planned one none (`null`), a cut round no `runs_planned` (a check that was cut off keeps the number it planned). `end_s` of a running or planned segment is expected: a round takes the median of the finished ones, else the plan's `round_s`, no round ends after the check begins, and the last segment ends where `eta` says the run does: when a campaign's window ends it first, at the window, in the round that is cut there and with no check after it. Planned rounds are there while the run searches and when its process died: only as many as the end counts on, which the time or a search that settles makes fewer than `rounds.planned`. What is `planned` on a run that is not live begins where it ended, right after the round that was cut: a run that stopped, or failed with a message of its own, has only its check left there. The check is absent when no case is held back, on a finished run that had nothing to check, and as a plan on a study that trades measures whose search picks no point itself (`eta`): only a pick's check that runs or ran is drawn there; a bake-off has it alone. Empty on a queued run and on one that ended before its first event |
| `best.found` | `{elapsed_s, round, rounds_since, words}`: when the best was found, the finished rounds since, and *flat since round 4 (1 h 12 min)* or, with none since, *found in round 6, the last one finished* on a live run and *found in round 6* on one that is over; `null` while the starting point is the best |
| `best.steps` | `[{s, pct}]`, the best so far per finished round: `tries`' `best_line` on the timeline's seconds |
| `kept` | `{rounds, combinations}` a stopped, silent or dead run keeps: the finished rounds, and the rows of `combinations` that are `full` or `quick` and that the run recorded (a round that was cut off is not: it is run again); `null` on a bake-off |
| `ran` | on a run that is not live and searched, `{line, rounds_done, rounds_planned, combinations, used_s, used}`: *All 14 rounds · 163 combinations tried · 17 h 42 min*, *6 of 14 rounds · …* when it did not run them all; `combinations` are counted as `how_it_ran` counts them (those measured, the starting point among them, where the table also has those that were refused), and `used_s`, in words `used`, is what it ran; else `null` |
| `spent` | as in the verdict document below |

**`combinations`** (`evolvekit/app/combinations.py`) is `{run, live, bakeoff,
measures, settings, start, counts, rows}`, read from the run's own files and
cached on their stamps:

| Key | Holds |
|---|---|
| `run`, `live`, `bakeoff` | the run; whether the run has a process (on a run per kind of case: whether the shown group's search or check is going); a bake-off has no search, so `rows` is `[]` |
| `measures` | every measure of the study: `{name, label, unit, direction, goal, help}`, `goal` on the first goal |
| `settings` | every tuned setting and data change, in the study's order: `{name, label, type, today, today_text, low, high, choices, help}`; `today` is the starting point's value, `today_text` that value as `results` writes `old_text`. `[]` in a code study |
| `start` | the starting point: `{id, n, measures, quick_measures, settings, cases}`; `quick_measures` are its measures on the quick look's cases (`{}` without a quick look), what a quick row is read against. `id` is `null` before it ran |
| `counts` | `{all, running, full, quick, failed, out}`: each row has one state, so they add up to `all` |
| `rows` | one per combination, by number, the starting point left out |

A row has `id`, `n` (the number people see), `round` and:

| Key | Holds |
|---|---|
| `state` | the first that holds: `running` (of the round a live search is in, and not yet measured), `out` (never measured, or measured and not counted), `failed` (its runs did not finish; a run that worked on its retry makes nothing failed), `quick` (stopped before every study case, or cut off by a stop with a result), `full` |
| `why`, `why_kind` | one plain sentence (empty for `full` and `running`) and its kind: `time`, `error`, `rule`, `twin`, `quick`, `stopped` or `null` |
| `reason` | the `key` of its reason in `status`' `runs.reasons`; `null` for `full`, `running` and `quick` |
| `same_as` | of a repeat, the `{id, n}` of the combination whose values (in a code study, whose change) it has, the starting point's as `start` has them; `null` on every other row (a twin by its results has values of its own) and where the run does not say which |
| `came_from`, `came_from_start` | the parent's `{id, n}`; `null` for a child of the starting point, and then `came_from_start` is `true` |
| `by` | `search` for values drawn without a model, `ai` for a model's, else `null` (also an operator the engine does not know) |
| `finished_s` | when its last run finished, in the seconds the run had been running (the time between sessions left out); `null` while it runs or when it never ran |
| `best` | `true` on the combination the strip's best so far names |
| `checked` | the verdict document's decision (`use`, `keep`, `worse`, `single`) on the combination the final check checked; `null` on every other row, while the check runs, without an answer, and for a kind of case whose *use* the run still holds back. Of a run that trades measures, every combination with a finished pick of the run in `picks.json` has the decision of its latest one (by its `n`; a pick on other held-back cases counts too), also while another pick is checked; every other row `null` (where `picks.json` cannot be read, the final check's as above). The page names such a row's pick as the trade-off document's `picks.used` does (*Pick 2: use it*); where the served trade-off cannot name it (none is served, as while the run searches again; a sentence; no such entry) such a row says *Pick: use it*, never *Final check* |
| `change_pct` | the goal's change against the starting point on the cases it was run on, positive when better, as in `tries`; `null` while it runs, without a result and for `failed` |
| `measures` | `{name: value}`, the averages on the same cases; a missing one is left out, never estimated |
| `on` | on how many cases its `measures` are; `null` without measures, where the run's events do not say, and when they are not all over as many |
| `today` | on every row but a `full` one: `{name: value}`, the starting point's `measures` on those very cases; one it does not have on each of them is left out |
| `texts` | `{name: text}`, the values of its data changes in words, as `results` writes `new_text` (*2.82 (×0.939)*); of no other setting |
| `settings`, `differs` | `{name: value}` of the tuned ones, and the names that are not the starting point's; empty when the run kept none (a repeat, an answer that could not be applied) |
| `diff_stat` | a code study only: `{added, removed, files}`, `files` a count; `null` when the change is not written yet or could not be applied |
| `cases` | `{of, lower, higher, same, failed, by_case}` at the furthest stage it reached: `by_case` is `{case, outcome}` per study case in the study's order, `outcome` the goal's value against the starting point's (`lower`, `higher`, `same` below 0.05 %), `failed`, or `null` (not run); the counts count them |

`download/combinations` is `<name>-combinations.csv` (of a run per kind of case
`<name>-<kind>-combinations.csv`): the starting point first
(its `state` is *starting point*), then every row: `number`, `state`, `why`,
`round`, `came_from` (a number), one column per measure (`<name> (<unit>)`),
`change_pct` and one per setting. UTF-8 with a byte order mark and a comma, so
Excel opens it with a double-click; a switch is `on` or `off`, and text that
begins with `=`, `+`, `-` or `@` gets a leading `'` so that no spreadsheet runs it.
`combinations.reasons(document, failures)` counts the rows of `core`'s document
and the failed runs (`failed_runs`) per reason. The words of `twin` say what its
rows share with another: *The same values as another combination.*, or, where
both kinds occur or a round was cut off, each with its count (*10 had the values
of another combination, 3 more in the round that was cut off, 2 gave the same
result on every run.*; the first is the count of `how_it_ran`).

**`tries`** (`evolvekit/app/tries.py`) is every combination that ran, digested for the
chart, Settings, Cases and Code. Beside the wall hours (`*_h`, `restarts`) the
same moments are in the timeline's active seconds (`*_s`), `null` where the
events do not say:

| Key | Holds |
|---|---|
| `run`, `available` | the run; `false` before its first event. Until a run has finished the lists are empty, and `objective`, `minimize`, `base`, `full_stage` and `quick_cases` are left out |
| `objective`, `minimize` | the goal's measure, and whether lower is better |
| `base` | the starting point's id |
| `full_stage`, `quick_cases` | the stage of the full look, and on how many cases the first look is |
| `cases` | the study cases, as the run names them |
| `combinations` | `{id, n, round, parent, base, start_h, end_h, end_s, pct, change_pct, full, failed, excluded, best, cases, params, failed_runs, diff_stat}` each, the starting point (`base`) among them: `change_pct` is the one figure (`combinations`' own), `pct` the mean of each case's change, for older readers; `cases` is `{stage: {case: percent}}`; `diff_stat` is `{added, removed, files}`, `files` a list, in a code study only. What a row of `combinations` is called by its `state`, the page takes from there |
| `best_line` | the best so far in that figure, `{h, s, id, n, round, change_pct}` per finished round, whose last point is the strip's |
| `best` | the same in `pct`, `{h, pct, id}`, for older readers |
| `rounds` | `{round, start_h, start_s}` each |
| `running` | what runs: `{id, stage, since_h, start_s, done, need, full}`, `done` of the `need` cases of its stage |
| `restarts`, `restarts_s` | when each later session began |
| `parameters` | the tuned settings as the run declared them: `name`, `type`, `default`, `low`, `high`, `choices`, `log` |
| `now_h`, `end_h`, `done` | where now and the axis' end are, and whether the search has ended |
| `check` | the final check as far as it got, by the verdict's own summary: `{pairs, runs_per_case, cases, per_case, mean, ci95, range90, chance, worst}`; `null` before it |

`tries/{combination}` is one combination in full: `id`, `generation`,
`operator`, `parent_id`, `rejected`, `reject_reason`, `last_failure`, `gated`,
`stages_reached`, `kpis`, `parameters` (its values and which changed),
`evaluations` (every run, with what a failed one printed and how it was started),
`diff` (a code study's, else `null`) and `by_case`, `[{case, outcome,
change_pct}]` per study case in the study's order: its row's cells in
`combinations` with by how many percent the goal's value is better than the
starting point's there, `null` where it did not run. A combination of the round
in progress, which has no row yet, is answered from its events: its runs, no
parameters.

**`results`** is a run's results for the page and the report, as the study it was
started with describes them (409 on a run per kind of case before any group
has begun):

| Key | Holds |
|---|---|
| `run`, `phase`, `study`, `harness` | the run, its job's phase, the study's name and the harness's title |
| `headline` | the search in a sentence, *not checked*: the report's, under the verdict |
| `learned_pct`, `improvement_pct` | the change of the plain averages on the cases it learned from, both the same; the document's `learned_from.pct` |
| `goal` | as in `status` |
| `final` | the final check: `state` (`confirmed`, `unclear`, `same`, `worse`, `single`, `skipped`, `stopped`, `missing`), `line` and `advice`, `decision` as the document has it, `n` (cases), `seeds` (runs per case), `mean`, `ci95`, `range90`, `worst_pct`, `chance`, `chance_words` (the document's figures), `rule` (in its own sentence), `rule_note` (what its chance is of, as the status route's; `rule` and `rule_note` are absent, not `null`, where nothing decides, or no check did) and `posterior` (`false` of a check from before this rule), `failed_more`, `levels`, `numbers_from`, `why_keep`, `not_run`, `read_twice` and `next` (sentences), and `recheck`, `{seeds, seconds, over, label, why}` where *Check with more runs* is offered, else `null` |
| `kpis` | every measure, `{name, says, unit, help, direction, training: {start, best}, test: {start, best}}`, and with an answer `change_pct` and `outcome` (as `measures`, but `direction` is always the measure's own) |
| `guardrails`, `rules` | the limits as `{kpi, max, min}`; a sentence per rule of the study, then per limit (*Longest leg at most 5 km*, the words the combinations table says it broke) |
| `changed` | every tuned setting and data change, `{name, label, help, old, new, old_text, new_text, changed, low, high, choices}`, the last three as in the document; a code study has one row |
| `by_case` | `{learned, held}`, rows of `{case, start, best, runs, failed, change_pct}`; a `held` row's `change_pct` and `outcome` are the document's (no `outcome` while the run is live) |
| `cases` | the case files, `{training, test}` |
| `context` | `time_per_case_s`, `hours`, `runs_per_case`, `tried` (combinations, the starting point among them), `started_at`, `took`, `compared_with`, and the set-up as the run itself recorded it in the `study.yaml` it keeps: `application` (`{name, version}`), `harness` (`{title, version}`) and `cases` (`{training, test}`), each `null` where the run recorded none, never today's study's |
| `best_id`, `is_seed` | the best combination's id, and whether it is the starting point |
| `downloads` | the exports it offers, `{name, label}` |
| `can_continue` | as in `status` |
| `summary_text` | what *Copy a summary* copies |
| `saved_line` | the document's `converged.line`, when it has one |
| `bakeoff` | on a bake-off, as in `status` |
| `per_group` | on a run per kind of case: `group` (the one shown), `order`, the run's `decision`, `line`, `advice` and `rule` (the sentences of `rule.md`), `groups` (`{name, decision, line, cases}` each), `by_case` (every group's held-back rows) and `case_groups` (`{name, group}` per case) |
| `measure`, `numbers_from`, `found`, `near`, `held_back`, `measures`, `check`, `why_not_search`, `why_keep`, `unchanged`, `how_it_ran`, `time_note`, `planned`, `spent`, `against_defaults`, `candidates` | the verdict document's, where it has them |

While a run per kind of case holds a kind's *use* back, its results withhold
what its document does (`groups`, below), their `kpis` have no `change_pct` or
`outcome` and `null` for `test.best`, and `final` is `pending` with no figures
(`state` `missing`, `confirmed: false`).

`groups.json` (`"format": 2`) holds what the grouping found: `method`
(`features`, `tags` or `one`); `assigned`, how the held-back cases were put
in groups (`stump` by the rule, `tags`, `one` for a single group, `nearest`
to the nearest group's centre when no single split tells the groups apart:
an asked-for 4 or 5 groups, or 2 or 3 left by a merge whose cases to learn
from no one split separates); `k`;
`silhouette`, the best one tried (kept on a single group too, when groups
were tried and did not separate clearly); `min_silhouette` (0.5, not on a
grouping by tags); `groups`, `{name: {training, test, merged_from}}`;
`stump`, the rule over the cases to learn from (`{feature, thresholds,
sides, misplaced}`); `accuracy`, `{training: {right, of}, held_back: {right,
of}}` (the cases to learn from the rule puts in the group they were found
in; of the held-back cases the rule could read, those it puts in the group
whose centre is nearest — the notes name the others); `features` (a value
that is not a number is `null`; a case to learn from with one is left out
of making the groups and joins one afterwards, and a note says so), `describe`, `notes`, `cases`, `tags` and `stamps`. A study's
file of format 1 grouped by features counts as out of date (the Cases view
shows no group from it, and the next `study groups` or start of a run per
kind of case computes the groups again), since it placed the held-back cases
by k-means; one grouped by tags
means the same and is read as it is; a finished run's own copy is read
whatever its format, and its `rule.md` keeps the sentence it was written
with.

**A study with a schedule.** `GET /api/studies/{name}` then also has:

| Key | Holds |
|---|---|
| `campaign` | `scheduler.campaign_state`: `state` (`draft`, `armed`, `paused`, `complete`, `ended`), `next` and `edge` (the windows' next edge, `start` or `end`), `line` (*Campaign · next window Sat 00:00*), `tone`, `missed`; `history_line`, when the campaign's own runs ran, on the window clock (*Ran in its windows: Sat 00:04 – Sun 09:27*, one span per session joined by "; ", then *and on Sat 10:00 – … by hand* for a person's session, *…* while one goes on; `null` before any ran); `history_by_run`, `{run: line}` for every run with a session kept, for the Past runs list |
| `schedule_presets` | the windows *When it runs* offers |
| `schedule_hours` | the hours of search one week of its windows gives, in real hours: weekends about 48, weeknights 25; under a rehearsal clock that week's hours divided by its speed (a weekend at 120 × is 0.4) |
| `campaign_left_s` | the campaign's search time left on its run, in seconds (the run's plan less what its sessions used, plus the hours `budget.hours` has grown since the run was planned); `null` before its first run |
| `next_window` | `{"at", "edge", "words"}`: the windows' next edge from the home's clock even when the campaign is finished (`campaign.next` is then `null`), `words` as the engine says them (*Sat 00:00*): the scheduled *Continue*'s button; `null` when no window is left |
| `new_run_waits` | `true` while an armed campaign waits to start a fresh run after the latest one (its `after` is that run): no *Continue* is offered then |

Any study's document also has `clock: {"line", "speed"}` while a rehearsal
clock is on, so Set up can say a week of windows on both clocks (*Search
through the whole window (about 47 h on the rehearsal clock, 23 min of real
time; done around Sun 22:54)*) and the Study page shows the rehearsal notice.

`plan` then has `window`: `{"line", "starts", "done"}`, the plan on the
windows from the home's clock (a rehearsal's too), spreading the plan's hours —
or, when the campaign's run is finished and its next window would go on with
it, the campaign's search time left and a final check — *starts Sat 00:00; about
18 min of search; done around Sat 00:18* (*starts now* inside a window; *…:
more than its windows give before its Until (30 Nov)* and no `done` when they
give less; *its schedule has no window left*) — and its `summary` ends with
that line instead of *done around 17:34*. While that line spreads the study's
own hours and they are less than the windows give, `plan` also has
`whole_window`: `{"hours", "done", "done_words"}` — the real hours of the
windows that end within the week less the final check the plan makes for them
(never more than the week's hours), and where the plan line would then end
(*Sun 22:54*); absent when the study's hours are already that much. `start` arms the campaign
(`{"scheduled": true, "renewed", "words", "campaign"}`), or with
`{"now": true}` starts a session at once, by hand. `continue` raises the
campaign's search time by H hours (the study's hours when not said;
`budget.hours` grows by H in `study.yaml`), arms the campaign again and
launches nothing: `{"scheduled": true, "run", "hours", "next", "edge",
"words", "campaign"}`, `words` being *Scheduled 18 min more for the next
window (Sat 00:00)* (inside a window: *Scheduled 18 min more: its window is
open now, until Sun 23:59*). The run must be the study's latest and able to
go on (409 otherwise, or while anything of the study runs); 400 when H leaves
the campaign under 10 minutes of search. The next window's tick continues the
run, never sooner. `campaign.json` keeps `sessions`: `[{"run", "session",
"from", "to", "by_hand"}]` on the window clock — `from` the tick's time when
it launched the session (a person's: the home's clock at the launch), `to`
the campaign's last tick before the one that saw it end (its `ticked_at`, so a
span never runs on to a tick long after while the app was off; `null` until
then). `campaign_state` says an ended session ended at that last tick before
any tick writes it, so the history never shows *…* for a run that is over.

**The verdict document.** The verdict is computed in one place:
`build_verdict(root, run)` in `evolvekit/app/verdict.py`. It reads the study
folder, the run's `job.json` and its `confirm/final/` files, needs no server,
and returns one document. The Study page (through `results`), `evolvekit
study verdict`, `study wait` and the report (`study report --markdown`,
`evolvekit/app/report.py`) all render from it, so they cannot disagree;
`evolvekit study verdict NAME --json` and `GET …/verdict` give it. Its keys keep
the engine's names. `results` carries some of them under the same names (above);
`found`, `near`, `measures`, `check`, `why_not_search` and `unchanged` have no
say in `decision`, `line` or `advice`:

| Key | Holds |
|---|---|
| `schema` | 2 (1 before the verdict read a chance of a gain); bumped when a key changes meaning |
| `study`, `run`, `phase` | the study's folder name, the run, and where the job is (`queued`, `starting`, `search`, `check`, `done`, `stopped`, `failed`) |
| `decision` | `use`, `keep` or `worse` by the rule; `none` (nothing beat the starting point), `single` (one held-back case), `pending` (no final check yet), `stopped` (the check was stopped), `skipped` (any other skip, such as no held-back cases); of a run that trades measures its standing pick's, else `skipped`, `stopped` or `pending` |
| `reason` | with `none` and `skipped`: the sentence the run recorded |
| `not_run` | `true` with `skipped` when the search stopped before its first round: `line` is "The search did not run: <why, in plain words>." (such as *there was not enough time left for its first round*), the advice says nothing was searched and to continue it; the page, its Past runs and Home's card say the same and offer *Continue*, never "found nothing better" |
| `line`, `advice` | the verdict's one sentence, as the Study page shows it, and the sentence after it |
| `measure` | `{"kpi", "label", "unit", "direction"}` of the measure that decided |
| `held_back` | `{"cases", "runs_per_case"}`, and with an answer `better`, `worse`, `same` and `failed`: how many rows of `by_case` have that `outcome` (absent without rows, and on a bake-off with no branch named); of a pick's check the rows, and so the counts, are those of the measure the answer is read on (`numbers_from`). `results` carries it |
| `mean_pct`, `ci95_pct`, `range90_pct`, `worst_pct`, `chance`, `chance_words` | the paired statistics, in percent of the starting point: the posterior mean, its 95 % credible range (for engineers), `range90_pct` its 90 % range -- the 5 % and 95 % quantiles, the range the page, the card, the report and the assistant show, named "90 % range" (`null` for a final check written before A1, which shows its 95 % range) -- `worst_pct` the 5 % bound the rule reads and `range90_pct`'s low end, the same number (the change is at least this with a 95 % chance), `chance` the chance of a gain; with goals in order of importance, those of the level the answer is read on (`numbers_from`); on a one-measure or levels answer whose held-back cases all moved by exactly the same amount, `tied` is `true`, `range90_pct` and `ci95_pct` are `null` and `signs` is the sentence that stands in for a range ("The same on every held-back case: 20.0 % better, read by the signs of its 4 held-back cases"); absent with `pending`, `stopped` and `skipped`, and on a `keep` whose every run gave exactly today's result (its `line` begins "No difference in any run"; the page shows that line and no band) |
| `levels` | with goals in order of importance: one entry per goal with the same keys (its own `chance` among them), its `kpi`, `label`, `unit` and `direction`, `state`, `compared_in` (the unit of the comparison) and `difference`, `deciding: true` on the one that decided and `read_on: true` on the one the answer is read on (the deciding one, else the level the comparison could go no further than) |
| `numbers_from` | with goals in order of importance: `{"level", "kpi", "unit", "deciding"}`, the level whose figures `mean_pct`, `ci95_pct`, `range90_pct`, `worst_pct` and `chance` are; of a pick's check `{"measure", "kpi", "role", "allowed", "unit"}`, the measure the answer is read on (`measure` its place among `measures`, from 1; `unit` `percent` or `absolute`, as it is compared): the figures are its own (in percent only when it is compared in percent, else `null`), `chance` is the smallest of the judged measures' chances and `chance_words` it in words at the comparison's own level. A pick's check also has `bound_pct` (what its sentence's "gains at least" is: the bound at the comparison's own level), `range_pct` (the central range from `bound_pct`, the range the Study and Compare pages draw for a pick, named `range_name`, "<level> bounds": the change is above its low end, `bound_pct`, with the pick's chance, and below its high end with it), `tied` (`true` when that measure moved by exactly the same amount on every held-back case) and `by_signs` (`true` when it is read by the signs of its held-back cases: `bound_pct`, `range_pct` and `range_name` are then `null`, and so are `range90_pct`, `worst_pct` and `ci95_pct`; the page and the report draw no range and say "read by the signs of its n held-back cases", and the amount when `tied`). The report draws a pick's range from `range_pct` under `range_name`; of a pick, `range90_pct` and `worst_pct` are the posterior's, for engineers, not its range |
| `measures` | of the check of a pick (tell one by `numbers_from.role`, or by `pick`, never by `measures`, which every finished document has: see `measures` below), its judged measures instead of every measure's averages: one entry per measure of its goal, the judged ones first in the goal's order, then those only reported: `kpi`, `label`, `unit`, `direction`, `role` (`must_gain`, `may_lose`, `report`), `allowed` (`{"value", "relative"}`, else `null`), `allowed_pct` (what it may lose in percent, when it is compared in percent), `mean_pct`, `ci95_pct`, `range90_pct`, `worst_pct`, `bound_pct` (in percent when it is compared in percent, else `null`; `bound_pct` the bound at the comparison's own level), `tied` (it moved by exactly the same amount on every held-back case), `by_signs` (it is read by the signs of its held-back cases: no `bound_pct`, no range, and `range90_pct`, `worst_pct` and `ci95_pct` `null`), `range_pct` and `range_name` (its range at the pick's own level, from `bound_pct`; the report's table draws it), `chance` (that it gains, or loses no more than allowed; `null` for a measure only reported, or without two cases with a result), `chance_words`, `gain_chance` (the chance of a gain, for engineers), `judged`, `read_on` (`true` on the one the answer is read on), `compared_in` (`percent` or `absolute`) and `difference` (the mean difference in the unit it is compared in); absent when every run gave exactly the starting point's result |
| `picks` | only on a run that trades measures: the study's picks that count for its held-back cases, whichever run they were of, `{"allowed": 3, "used": [{"n", "ordinal", "run", "id", "by", "decision", "line", "roles", "comparison", "seeds", "reads", "at"}], "left"}` (`ordinal` its place among the picks that count, the number every sentence names it by; `n` its number in `picks.json`, the key; `line` the pick's own verdict line, `null` while it is not finished or its comparison cannot be read; `at` when it finished, else when it started); `null` when `picks.json` cannot be read |
| `pick` | only on a run that trades measures: the `n` of its standing pick (its latest *use*, else its latest finished one), whose check the document is; `null` without one. Its sentences name it by its `ordinal` (its entry in `picks.used`), as every sentence for people does |
| `limited_by` | `"cases"` when the final check found that only more held-back cases could firm the answer up (the runs' own noise is a small part of what keeps it open), so it added no runs; on a keep, `why_keep` then says so |
| `learned_from` | `{"cases", "pct"}`: the cases the search learned from, labelled as such |
| `rule` | the fixed rule, in words; of a pick's check "Use when every judged measure passes: a chance of at least <level> that it gains, or that it loses no more than allowed (this study may check three points).", with `chance_is` beside it ("The chance is how sure the check is, from the held-back cases, that a judged measure gains, or loses no more than allowed; the smallest one decides.", which the report and `study verdict` print), at the level its comparison was declared with, and of a pick the search made in the order of the goal's levels with "The order and the tolerances of the goal say which." after it; not on a run that trades measures before a pick of it is checked |
| `by_case` | one row per held-back case: `name`, `start`, `best`, `change_pct`, `outcome` (`better`, `worse`, `same`, `failed`) |
| `changed` | the settings and data changes of the best combination: `name`, `label`, `from`, `to`, and `low`, `high`, `choices`, the range the study declared for it (as `combinations`' `settings` have them; absent on a code change and where none was declared). `results`' `changed` rows have the three too |
| `unchanged` | the labels of the tuned settings and data changes the best combination left as they were; absent on a code study, before there is a best, and on a bake-off with no branch named |
| `found` | when the search found its best: `{"round", "of", "rounds_since", "line"}`, `of` the rounds that ran: "The best was found in round 9 of 14. The last 5 rounds found nothing better." (with none since, the first sentence). Absent while the run is live, when the starting point stayed the best, on a bake-off, when no round ran, and on a study that trades measures (no point of it is the search's best) |
| `near` | how many other combinations came about as close on the cases the search learned from: `{"count", "within_pct", "floor_pct", "line"}`, "12 other combinations came within 1.0 % of it." `within_pct` is how much one run of a combination varies, the goal's `cv` of the status document's `progress.noise` in percent, to one decimal and at least 0.1; counted are the rows of `combinations` in the state `full`, the best itself left out, whose `change_pct` is at most `within_pct` from the best's, on either side (the search's ranking and the change of the averages can differ, so the best need not have the largest); `floor_pct` is the best's less `within_pct`. Absent while the run is live, when the noise of the goal was not measured (no source, or one run per case that repeats itself), with goals in order of importance, on a bake-off, when the starting point is the best, and on a study that trades measures |
| `measures` | (of a pick's check, the `measures` above instead: tell them apart by `numbers_from.role`) every measure of the study on the held-back cases, the goal first: `{"name", "label", "unit", "direction", "goal", "start", "best", "change_pct", "outcome"}`; `start` and `best` are the averages over the final check's runs, `change_pct` is by how many percent it is better by `direction` (negative when worse), `outcome` is `better`, `worse` or `same` (less than 0.05 % apart), as `change_pct` says. The goal's `change_pct` is the decision's own figure, `mean_pct`, not the change of the averages; with goals in order of importance each goal's is its level's, `null` when that was compared in the measure's own units. It is `null` too without both values and, for another measure, from a start of 0 (`outcome` then goes by the averages). `direction` is the one the study gives a goal, every one of them, else the measure's own. Only when the answer has figures: absent with `pending`, `stopped`, `skipped`, `none`, a change no run told from today's, and a bake-off with no branch named. The rows of `results`' `kpis` have the same `change_pct` and `outcome`, but their `direction` is always the measure's own: a page reads `measures` |
| `check` | how much the final check ran: `{"elapsed_s", "runs_per_case", "reads", "line"}`, "5 held-back cases, 6 runs each, read once."; `elapsed_s` is the time of the check that gave this answer (`null` when its events are gone), `reads` how often its answer was read; of a pick's check, the time of that check (`confirm/pick-<n>/`). Absent without a finished check, and on one written before it counted its reads |
| `why_not_search` | only on a `keep` whose search showed a gain (`learned_from.pct`) larger than the held-back figure (`mean_pct`): one sentence that says which figure is the answer, "The search showed 3.8 % on the cases it learned from, and it picked the best of many tries there; the held-back cases, which it never saw, are the answer: 1.2 %." (a loss reads "0.4 % higher", in the goal's own word). Never on another decision, without a figure, on a bake-off, on a study that trades measures, or with goals in order of importance read on another level than the first |
| `candidates` | only on a bake-off's run (`study bakeoff`): one entry per branch in the order given, `ref`, `commit`, `decision`, `line`, and with an answer `mean_pct`, `ci95_pct`, `range90_pct`, `worst_pct`, `chance` — each against the starting point by the same rule; `same: true` and no figures on a branch whose every run gave exactly today's result, and `today: true` besides on a branch at the starting commit; `by_case`, the branch's held-back rows in the keys of `by_case` (none on a branch at the starting commit) |
| `groups` | only on a run per kind of case (`per_group: true`): `{name: document}`, each group's own verdict document built from its folder `runs/<id>/groups/<slug>/` (with `group`; a group whose search has not begun is `pending`). The run's own document then has no figures, `levels`, `learned_from` or `changed` of its own: its `decision` is `pending` or `stopped` while a group has no answer, `use` only when every group checked on two or more held-back cases says use, `single` when no group has two, else `keep`. With several groups they are judged together: a group's *use* is read only once every group is checked, Holm's step-down over the groups then decides which of those *use*s stand (until then such a group is `pending`, *Its answer is read once every kind of case is checked.*); `held_back` counts every group's cases, `by_case` holds every group's rows, each with its `group`, `rule` adds the top-level rule, `rule_lines` are the sentences of `rule.md`, and `spent` (with AI) is every group's together, its `requests`, `tokens_in`, `tokens_out` and `tokens` added up too. A group whose answer is still held back has, as every `pending` document, no statistics (`mean_pct` to `chance_words`), and no `levels`, `numbers_from`, `near`, `measures`, `why_not_search`, `check` or counts in `held_back`; its `measure` is the first goal, and its rows of `by_case` have no `outcome`, and `null` for `best` and `change_pct`, in its document, in the run's own `by_case` and in its `results`; the run's own `held_back` has the counts over every group's rows once the run is not live and no answer is held back |
| `files` | the exports in `runs/<id>/downloads/`, relative to the study folder |
| `tradeoff` | only on a run that trades measures: its trade-off document, `runs/<id>/tradeoff.json`, relative to the study folder, also of a run that was stopped (the report lists it under *Files*, `study verdict` and `study run` name it); `null` while there is none (the search goes, it was aborted, or nothing but the starting point ran). Until a pick of it is checked there is no `rule`, `decision` is `skipped` once it is done, `line` "No point of the trade-off has been checked." (or, when the search's own pick was refused, the sentence why), `advice` "Pick a point of the trade-off to check it on the held-back cases (evolvekit study pick <study> <id>), or keep today's settings." while one can be picked, else "Keep today's settings: <why not>.", `measure` the first of its measures, and `files` and `changed` are empty. Once one is, the document is its standing pick's check: `line` "Use: <sentence>.", "Keep: <sentence>." or "Worse: <sentence>." (a pick whose chances would pass as the study's only check but not at the level a pick needs: "Keep: as the only check it would pass, but a pick needs <level>: <sentence>.", the level its own comparison was declared with), `advice` on use "Use the settings of pick 2: they are probably better on cases the search never saw, on the terms you set.", else the advice of a keep or a worse and "You have 1 pick left." (with ", but no point can be picked now: <why>" when none can be, for another reason) or "The three picks are used; a new study that holds back other cases can check more."; `measure`, the figures and `by_case` are of the measure the answer is read on, `held_back.runs_per_case` and `changed` the pick's; the report adds a table of the judged measures and a line per pick |
| `started_at`, `finished_at`, `elapsed_s`, `rounds`, `combinations` | how it ran |
| `planned` | `{"rounds", "combinations"}` the plan promised; not on a bake-off |
| `time_note` | only when the study's time per case is below the harness's own: "Tuned at 5 s a case; PyVRP's own time is 1 min: settings found here may not hold at a longer time limit." — Set up says it too (the Time row and the plan's notes), and The run and the report under *How it ran* |
| `how_it_ran` | whenever fewer rounds ran than planned: one sentence, such as "Ran 2 of the 11 planned rounds (25 combinations, about 132 planned): the time ran out; …", with the reason from the stop (*the time ran out*, *the search time was used*, *stopped*, *the search stopped early (…)*, *the AI budget was used up*); when every round ran but some combinations repeated one already tried, "Ran all 17 planned rounds (176 combinations, about 204 planned): 29 of the combinations tried repeated one already tried and were not measured again." (what it knows, not a claim that it is the whole shortfall) — the Study page shows it on The run, under *How it ran* |
| `converged` | only when the search ended early because it settled (`search.converged` in `job.json`): `{"rounds", "planned", "saved_s", "spent", "line"}` -- the rounds it ran of the planned, the seconds of search it left (`final.saved.s`; `null` while the final check has not said), whether the final check spent them, and the line: "The time the search saved went to the final check: more runs per held-back case, read once more." when it did, else "The time the search saved (about 20 min) was not spent: …" with the reason (only more held-back cases could firm up this answer, not more runs; the final check's first read already gave the answer; no more runs could be added to the final check). `how_it_ran` then says "…: the search settled (no round gained beyond the noise for 4 rounds in a row), so it ended early." The line is empty when nothing was saved. `results` carries it as `saved_line`, and the Study page's The run, the report's *How it ran* and `study verdict` say it after `how_it_ran`. A fact about the search, never about the result |
| `against_defaults` | only on a warm-started study (`study new --warm`) whose final check answered: the same held-back runs of the side the verdict names (the new settings on `use`, else the starting point, which is the previous winner) set against the runs of the latest finished study on the harness that started from the harness defaults (a settings study, not warm-started, with no start set by hand and no setting given by the study), paired run by run on the same case content (the case file's sha256) and the same run of the final check (its seed), read once by the same rule (no extension, no Holm). `{"measured": true, "decision", "chance", "range90_pct", "mean_pct", "line", "side", "note", "from": {"study", "name", "run", "cases", "seeds"}}` with the line "On the same held-back cases, against the harness defaults (the new settings): probably better: 5.8 % lower tour length, …" in the final check's own words; or `{"measured": false, "why", "line"}`, "Against the harness defaults: not measured (it held back other cases)." (the reasons: *no finished study on this application started from the harness defaults*, *it held back other cases*, *its final check has no runs on the same cases and runs*, *it ran at another time per case*, *it ran on another version of the harness*, *<that study's name> chose this study's starting point on these same held-back cases, so they cannot tell*, *the other studies could not be read*; nothing in it can cost the answer: any failure is logged and is "not measured"). The comparison is kept in `confirm/final/against_defaults.json`. Information about the same runs, never another answer: it never changes `decision`, `line` or `advice`. Because it reuses the runs the main answer was read on, it is selected on: measured on 10 000 seeded studies with no true difference anywhere, it says use in 6.2 % ± 0.24 overall, 14.9 % ± 1.2 after a main *use* and 5.4 % ± 0.24 otherwise. `against_defaults.json` has `reuses: true` (for engineers) when that study is in the warm study's own chain (it, or a study warm-started from it, chose the starting point on these same held-back cases: the usual path); the line is then not measured, "Against the harness defaults: not measured (Depot summer chose this study's starting point on these same held-back cases, so they cannot tell)." with no number, because on that path, measured on 20 000 seeded pairs with no true difference (the defaults study said use in 8.6 % ± 0.20 of them; the 1711 that did), the comparison would say use in 91.9 % ± 0.66: it would replay the choice. The same holds when the chain's root started from the defaults and held back any of the same cases while the line would be read against a later study from the defaults: a configuration's effect on a case is the same in every study, so that study's runs carry the case effects the root chose on (decision 17). Measured with no true difference, such a line would say use in 76.5 % when the cases vary more than the runs and 9.9 % the other way round (86 % and 17 % when a run repeats exactly at its seed), so it is not measured either, naming the root. `results` carries it, and the Study page (under the advice), the report and `study verdict` say its line |
| `why_keep` | only on a `keep` whose held-back cases all moved the goal's way while its range still allows a loss: one sentence after `line` that says why it is still keep, "Every held-back case was lower (3.1 % and 8.2 %), but with only 2 cases the range is too wide to rule out a loss: hold back more cases for a firmer answer." (up to three cases' figures, else "Every one of the N held-back cases was lower"); never on `use`, `worse`, a keep with no difference or a goal with levels (the range there is the level the answer is read on, while the held-back rows are the first measure's), and never a gain; on a check limited by its cases (`limited_by`) a keep says that instead. `results` carries it (and its `final`, and the text to paste after its *Final check* line), a finished card's `verdict`, the report and `study verdict` say it after the line |
| `spent` | only on a run with AI help: what its AI spent, from the run's `usage.jsonl`: `{"usd", "cap_usd", "line"}` with the line "AI: $0.87 of $1.00", or `{"requests", "line"}` ("AI: 14 requests") for a provider that counts requests; both also have `requests` (for a provider that counts dollars, the number of AI calls), `tokens_in`, `tokens_out` and `tokens` (their sum), so `usd` tells the two apart; a fact, not a claim |

**The trade-off document.** A study that trades measures writes
`runs/<id>/tradeoff.json` whenever its search ends, also when it was stopped
(`execute.write_tradeoff`), under its own goal; its `points` on the curve are
those of the search and of `progress.tradeoff`. `evolvekit study rerank NAME
--goal FILE` writes `runs/<id>/tradeoff.<name>.json` under another goal, or the
same one, and prints it with `--json` (`evolvekit/harness/rerank.py` reads the
run, `evolvekit/evaluate/tradeoff.py` builds the document). It holds no verdict:
nothing in it was checked on the held-back cases. Its keys keep the engine's names:

| Key | Holds |
|---|---|
| `schema` | 1 |
| `study` | the study's folder name |
| `goal` | `measures`, one to three of `{"kpi", "says", "direction", "unit", "compared", "at_worst"}`: `compared` is `log` (as a percentage; `unit` is then `%`) or `absolute` (as a difference in `unit`), fixed per measure by the starting point; `at_worst` is `{"value", "relative"}` or `null`. With levels also `levels`, `{"kpi", "says", "direction", "equal_within"}` each in order, and with a balance `balance`, the weights as shares of 1 |
| `start` | `id` and `values` of the starting point, its row as written |
| `points` | one entry per combination that was run, the starting point among them: `id`, `settings` (name to value), `round`, `values` (every measure the study and the harness declare, in its own units), `gain_pct` (against the starting point in percent, positive in the goal's direction; in the declared one for a measure that is not in the goal; `null` where a percentage says nothing), `noise_pct` (on the same scale: two equal combinations read further apart than this about 16 % of the time; `null` where nothing was estimated), `beats_start` (better than the starting point on every measure of the goal by more than the point's own `noise_pct`; `false` without that, and for every point while a measure of the goal has no noise estimate), `full_data`, `on_curve`, `beaten_by` (a combination of the curve that beats it, or `null`), `broke` (the limit it breaks, in words, or `null`) and `rank` (from 1; `null` when it is not ranked, and for every point of two or three measures without a balance). Without full data `values`, `gain_pct` and `noise_pct` are empty: those cases were others |
| `better` | `ids` (the points with `beats_start`) and `unknown` (the goal's measures without a noise estimate); served with `says` (the tab's opening sentence) and `row` (those points' Note) added: see [reference.md](reference.md#a-run-that-trades-measures) |
| `suggested` | points of the curve worth a look, `{"id", "why"}`: "lowest …" or "best …" per measure, and "the bend". Nothing is chosen by it |
| `picks` | `allowed` (3), `used`, the picks that count for the study's held-back cases (`n`, `run`, `id`, `roles`, `decision` -- `null` until its check is finished -- and `comparison`, its file relative to the study folder), and `left`; `null` when `picks.json` cannot be read |
| `notes` | what a reader must know, in sentences: how many combinations were tried (the starting point among them), measured on every case and are on the curve, in one line, whether the noise was counted and for which measure of the goal it is not known, how many have a measure, which are compared per case, and which measure of the goal does not count broken rules; in `tradeoff.json` also that no point was checked (while none of the run was), how many rounds the search ran and how it ended, and how many combinations broke a limit |

**`tradeoff`** (`GET /api/studies/<slug>/tradeoff?run=&goal=`, `jobs.tradeoff`)
serves the trade-off document of a run (else the latest): `runs/<id>/tradeoff.json`,
or with `goal` the re-ranked `tradeoff.<goal>.json` (`goal` the name in the file's
name, or the goal file's name, `cheaper` or `cheaper.yaml`). It is served whenever
it is on disk, whatever the run does: while a pick is checked the curve stays.
A run that searches again after its search ended (more time, a resume) removes
the file when its new search begins, so from then until that search ends the
route answers 404 "The trade-off is drawn when the search ends.". It is the file as written, which never changes, with these
laid over it, so the page calculates nothing:

| Key | Holds |
|---|---|
| `picks` | the study's picks now, from the same function as the verdict document's `picks` (`{allowed, used, left}`, `null` when `picks.json` cannot be read or the run trades no measures, as a re-rank of a one-measure run): a pick made since the file was written is in it |
| `n` | on each of `points` and on `start`: the combination's number in the Combinations table of the same run; `null` for an id the table has no row for |
| `others` | `[{goal, says}]`: the run's re-ranked documents, `goal` the `<goal>` of `tradeoff.<goal>.json`, `says` the words of its measures ("items picked and total"; `null` for one that cannot be read); `[]` without |
| `can_pick`, `why_not` | whether a point of this run can be picked now, and the sentence why not, as `POST …/pick` would refuse it (`verdict.pick_state`'s `can_pick` and `why`): held-back cases, the cases' contents, a pick still being checked, the ledger, a run that has not ended. On a re-ranked document `false` and "A pick is checked under the study's own goal; to pick under this one, use evolvekit study pick --goal FILE." |
| `served` | `{run, goal, written, searching}`: the run, the re-rank's `goal` (`null` for the study's own), when the file was written (its time, ISO), and `searching`, true only while a search after the run's search ended (more time, a resume) is being launched, before it begins and removes the file |

Without a document it is a 404 with one sentence: "The trade-off is drawn when
the search ends." while the run searches (its first search, or one after more
time or a resume); "This run does not trade
measures." for a run of one measure, from before trade-offs, or of goals in order
that were not searched as a trade-off, then with the reason when its copy of
`study.yaml` gives one ("This run does not trade measures: a point is checked on
at least two held-back cases, and this study holds back one."); of a run that
trades measures and has ended, the status's `progress.tradeoff.why` as a sentence,
else "This run has no trade-off to draw."; "There is no trade-off of this run
under <goal>." for a `goal` with no file. A file that cannot be read is a 409,
"The trade-off of this run cannot be read: <error>.". Nothing is written.

The page is plain HTML, CSS and JavaScript with no build step, under
`evolvekit/app/static/`: `app.html` (the shell), `css/tokens.css` (every
design token as a CSS variable, light and dark), `css/app.css`, `fonts/`
(Young Serif, Overpass, Overpass Mono as woff2, SIL Open Font License 1.1,
licences beside them), and `js/`: `core.js` (markup that escapes every value,
the API client, timers, toasts, undo), `parts.js` (one function per component
of the design, named as in its hand-over pack), `pepper.js` (Pepper's phases
and the mark, the design's own SVG), `plots.js`, `words.js` (what a state
says: the verdict mark, Pepper's phase, the card's lines), `drawer.js`
(drawers, Ask Pepper, the companion), `pages/*.js` and `app.js` (the router).
The page's own files are served under `/static/` without the key; nothing
loads from the internet. `docs/app/make_screenshots.py` takes this page's
pictures, of made-up studies that it writes itself (`tests/made_up_studies.py`).
