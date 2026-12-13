# evolvekit v2, stage 4: AI in the open

13 December 2026 · app lane · design session with the owner (ticks of 13 December; the look on the
canvas, see *The design pack*)

A study that uses AI help shows what the AI is doing, what it proposed, why, what came of each
proposal, what it has used, and exactly what was sent to it and what it answered. This document is
the agreed question list, the design that answers it, and what the build may and may not change. It
fills the places the stage 3 page reserved
([the study page design](2026-11-29-v2-study-page-design.md), section 6.9). It does not redesign
that page. No product code was written in the design session.

## 1. Why

From the owner's real cases (v2 plan, Table 1, obstacle 4): with AI in a study, the user cannot see
what the AI decided, and token use, for example with the Copilot CLI, is not visible enough during
or after a run.

Found on today's page (the made-up study `ai-running`, and the code):

- The page shows three totals (*AI so far*: `$0.50 of $1.50`, `49,742 tokens · 17 requests`) and
  nothing else. The AI tab is one sentence. *Proposed by AI* is a column of the table, off by default.
- **The AI's reason for a proposal is not recorded.** The prompt forbids it (*No explanation outside
  the code or diff blocks. No commentary, no preamble.*, `prompts._PROTOCOL` and `tree_prompts`).
- **Estimated tokens are not marked.** The Copilot CLI's tokens are estimated from the text when it
  reports none (`copilot_cli`, `estimate_tokens`), and `usage.jsonl` does not say which.
- **The cap ends the search.** When the next request could overspend the cap, no more AI changes are
  written and the search ends after its round (`driver._ai_room`); the final check follows. The page
  says this nowhere before it happens.
- The exact messages are kept (`traces/<id>.json`) and shown nowhere. They are in neither the study
  zip (`Home.export_study` holds the set-up only) nor *Copy a summary*.

## 2. Goals, non-goals, anti-goals

**Goals**

1. Each of the nine agreed questions (section 3) is answered within two clicks of opening the page.
2. One list of everything the AI proposed in the run on screen: what it changed, its stated reason,
   its result.
3. What the AI has used, per provider and model, while the run is live and after it: money where the
   provider reports it, requests where it does not, tokens with an estimate marked as one; and the
   cap, with what happens when it is reached.
4. The exact text sent and answered, readable in the app, for one proposal at a time.

**Non-goals** (the owner skipped these questions on 13 December; decision 1):

- AI's combinations compared with the search's own.
- A line saying whether AI measurably helped, in the page, the report or the verdict.
- Whether the AI was worth its money.
- A summary of what left the computer. (*Sent and answered* shows it for one request.)
- Any change to the search: the operators, their shares, the cap's rule.

**Anti-goals** (a build that does any of these has failed, even if every question is answered):

- Anything says *better*, *helped*, *worth it* or *use it* about the AI or about a proposal. Only the
  checked combination's row carries a decision, after the verdict has one, as in the table.
- A number is calculated in the page. Every number comes from a documented key (section 7).
- The AI's reason is shown as a fact. It is always in quotes and labelled as the AI's own words.
- Text sent or answered leaves the app: not in the report, the summary, a `.csv`, the study zip or
  a log line.
- A reply is rejected, or a request repeated, because it gave no reason.

## 3. The agreed questions (the acceptance test)

The owner ticked 16 questions on 13 December 2026: 9 Want, 7 Skip, none added. The seven skipped are
the non-goals above.

**The test** is stage 3's: a fresh reader, given a study and one question, finds the answer within
two clicks, starting from the page as it opens (Overview). A click is a tab, a row, a button, a link
or an (i); scrolling and hovering are not clicks.

**While it runs**

| # | Question | Where | Clicks |
|---|---|---|---|
| A1 | How much has the AI used so far: money, requests, tokens, per provider and model? | Overview: *AI so far* (the totals); AI tab: *Used so far* (per provider and model) | 0 to 1 |
| A2 | Is it about to hit its cap, and what happens when it does? | Overview: *AI so far* (of the cap, and the near state); AI tab: *Used so far*, its sentence | 0 to 1 |
| A3 | What is the AI doing right now? | strip: the state word (*Writing changes: 6 of 12*); AI tab: *Right now* | 0 to 1 |
| A4 | What has the AI suggested so far, and how are its suggestions doing? | AI tab: *What it proposed* | 1 |
| A5 | Are the AI's requests failing, or giving answers that cannot be used? | AI tab: *Gave nothing*; *Which* shows them in the list | 1 to 2 |

**When it has finished**

| # | Question | Where | Clicks |
|---|---|---|---|
| B1 | What did the AI suggest, one by one, and what did each change? | AI tab: the list, *What it changed* | 1 |
| B2 | Why did it suggest that? | AI tab: the list, *Why*; whole in the drawer | 1 to 2 |
| B3 | What came of each suggestion? | AI tab: the list, *Result* | 1 |
| B7 | Can I read exactly what was sent to the model and what it answered? | AI tab: a row's *Sent and answered* | 2 |

Two questions of stage 3 change with this stage. **R11** (*How much has the AI used so far?*) keeps
its place and its 0 clicks. **C5** was *What did the AI propose, and did it help?*; it becomes
*What did the AI propose?* (AI tab, 1 click). Its second half is a non-goal.

## 4. Approaches

Three ways to show the proposals were considered.

| | Approach | Gives | Gives up |
|---|---|---|---|
| **A** | **The AI tab has its own list, one row per request, and opens the table's drawer** | the reason has room; a request that gave nothing is seen; the same numbers and states as the table, from the same document | a second list of some combinations |
| B | No list: the Combinations table with the *Proposed by AI* chip on and a *Why* column | one table for everything | a sentence does not fit a table of 20 settings; cost, the cap and *Right now* have no place; the reserved tab stays empty |
| C | The proposals round by round, as a timeline | shows when the AI was asked | answers none of the nine questions better than a list sorted by round |

A is built. The owner left the how to the designer and approves it on the canvas.

## 5. The design

### 5.0 The design pack

The pictures are a Claude Design canvas, *evolvekit AI tab v2* (private to the owner); its address
and its state are in section 9. Its source is in the repository at
`docs/superpowers/design/2026-12-13-v2-ai-in-the-open-canvas/`: `canvas.json` and one `*.dc.html` per
artboard, in the tokens and parts of stage 3's canvas. **The canvas decides how things look; this
document decides what they say and where their numbers come from.** Where they disagree, this
document wins and the build log notes it.

| Artboard | Shows |
|---|---|
| 1 | AI tab, running, desktop, light |
| 2 | AI tab, running, desktop, dark |
| 3 | AI tab on a phone 390, light |
| 4 | One proposal: the drawer, and *Sent and answered* |
| 5 | The cap and the provider: four states of *Used so far*, dark |
| 6 | AI tab, finished, desktop, light |
| 7 | The other places: Overview's card, *What it cost*, a code study's row, a trade-off study's row, the report's section, nothing asked yet |

The study on the canvas is made up (*Tours with help from a model*). Its numbers are examples; the
build's own fixture decides.

### 5.1 What one proposal is

**One proposal is one request to a model that was to write one combination.** It has the
combination's number whether or not a combination came of it (the engine gives every request one).

- In a **settings study** the model writes the values of one combination, starting from one it was
  shown (`came_from`).
- In a **code study** the model writes one change to the code, as a diff, or by a coding agent that
  edits the files; every combination of such a study is a proposal.
- A request that was repeated because its first answer was a repeat is still one proposal
  (`request.attempts` says how many requests it took; each is counted in what was used).
- The AI's other requests (the notes it keeps between rounds, where a study has them) are counted
  in what was used and are not proposals.

**Who proposed a combination** is decided by its own record, not by a list of names: a combination
is the AI's when a model was called for it (the row's `provider` is not `none`). The table's `by`
follows the same rule from this stage on, so a search the engine lane changes needs no change here
(decision 6).

For each proposal the page shows three things:

| | Says | From |
|---|---|---|
| What it changed | the settings whose values differ from the combination it started from, as `today's name: from → to`; in a code study the lines added and removed and the files | computed by the server from the two combinations, never from the AI's text |
| Why | the AI's own sentence | recorded with the reply (section 6) |
| Result | the row's state and its figure on the cases it learned from, exactly as the Combinations table has them | the `combinations` document |

A result is a state and a measured figure, never a judgement. While the run is live every figure
stands under *on the cases it learned from · not checked yet*. After the final check the checked
combination's row carries the decision, and no other row carries anything.

### 5.2 The AI tab

The tab is drawn for a study that uses AI help, under the same strip as every tab (artboards 1, 2, 6).

**Left, wide: *What it proposed*.** One row per proposal of the run on screen, newest first.

| Column | Shows |
|---|---|
| No. | the combination's number; opens the drawer (section 5.3) |
| Round | the round it was written for |
| From | the combination it started from, or *the starting point* |
| What it changed | chips `setting from → to`; at most three, then *2 more*; a code study: `+6 −2 lines in 1 file`; a muted dash when no combination came of it |
| Why | the AI's sentence in quotes, at most two lines, cut with an ellipsis; the column's head says *the AI's own words* |
| Result | the state's glyph and word, the goal's figure (*2.1 % lower*), and for a failed or left-out row its `why` |
| | the link *Sent and answered* (section 5.4) |

- **States and chips** are the table's: *All*, *Full look*, *Quick look only*, *Failed*, *Left out*,
  and *Running* while live, each with its count. *Left out* opens a second row of reason chips, as
  in the table, among them *The AI gave no combination* (section 5.5).
- **Order.** Newest first (round, then number, descending). A click on *Round* or *Result* sorts by
  it; *Result* sorts as the table's default order does.
- 25 rows a page, as the table. While the run is live the list follows it without losing the chip,
  the sort, the page or the scroll position.
- Under the title, when the verdict has decided: one line from the server (`checked_line`), for
  example *The final check checked combination 87, which the search drew.* or *… which the AI
  proposed.* It names who proposed the checked combination and says nothing else.
- **A trade-off study** (two or three goals): *Result* shows each goal's figure
  (*tour length 1.8 % lower · late deliveries 0.6 % higher*) and no single one; a checked pick's row
  carries its own decision, as the table does. Nothing on this tab ranks the proposals.
- **A run from before this stage** has no reasons. The *Why* column is absent and one line above
  the list says *This run did not record the AI's reasons.* Such a run has no *Sent and answered*
  link unless its `traces/` are there.

**Right, narrow: three cards.**

- ***Right now*** (live only). The strip's state in full: *Writing changes: 6 of 12 for round 5*,
  then *about 34 s each · last answer 20 s ago*. When the AI is not writing: *Waiting for round 5's
  runs. It writes again for round 6.* When no more will be written: the cap's sentence (below).
- ***Used so far*** (*Used* when the run has ended). The big figure is money with the cap
  (*$0.58 of $1.50*) and a thin bar to the cap, or requests for a provider that counts requests.
  Under it one row per provider and model: `OpenRouter · claude-sonnet-5 | 20 requests | 58,300
  tokens | $0.58`. Under that the cap's sentence.
- ***Gave nothing*.** *3 of 20 requests*, then one line per reason. *Which* turns on *Left out* and
  the reason chip. Absent when every request gave a combination.

**The cap** (artboard 5). One key, `used.cap.state`, chooses the card's state; the page adds no rule.

| `cap.state` | Card | Says |
|---|---|---|
| `room` | calm | *At the cap the search stops after its round and the final check follows.* behind an (i) |
| `near` | warning tint | *$1.31 of $1.50.* *When it is reached the search stops after its round. The final check still runs.* |
| `reached` | as finished | *$1.49 of $1.50 · reached in round 9.* *The search stopped after round 9 of 14. The final check followed.* |
| `none` | calm | *No cap: this provider counts requests against your plan, not money.* |

`near` is on Overview's *AI so far* card too, as the same tint and the first sentence. The sentences
are the server's (`cap.line`); *The run*'s *How it ran* already says when the cap ended a search
(`how_it_ran`), and the two never disagree because both read the search's own stop reason.

**Tokens that are estimated.** A provider and model row whose tokens are partly or wholly estimated
shows *about 61,000 tokens*, and the total does too. The (i) says: *This provider did not report
tokens for every request; the rest are estimated from the text.* Money is never estimated: a
provider that reports no money shows requests.

### 5.3 One proposal: the drawer

A row opens the drawer of stage 3 for that combination (artboard 4), with one section added at its
top, ***Proposed by AI***:

- the reason, whole, in quotes, and under it *The AI's own words. Nothing checks them.*;
- *What it changed* against the combination it started from, on the range tried, as the drawer
  draws a change today; then one line *Against today:* with the settings that differ from today's;
- *The request*: `claude-sonnet-5 · 2,587 tokens sent · 451 answered · $0.031 · took 34 s`
  (requests in place of money for a provider that counts them; *about* before estimated tokens;
  *2 requests* when it was repeated);
- the button *Sent and answered*.

The rest of the drawer is stage 3's, unchanged: the state as a headline with its reason, *Case by
case*, the failed runs' output, *Compare with another*, *Save its settings file*; in a code study the
diff. The same section appears when the drawer is opened from the Combinations table or the chart,
so *Proposed by AI* in the drawer's origin line (today a word) becomes this section.

### 5.4 Sent and answered

A view over the list (a drawer; full screen on a phone), opened by a row's link or the drawer's
button, for one proposal (artboard 4, right).

- Its first line, always: *Stays on this computer. Not in the report, the summary or the study file.*
- ***Sent with every request*** (closed): what is the same for every request of the run (the study's
  description, the settings and their allowed values, the rules), with its size in tokens.
- ***Sent for this one*** (open): the rest of what was sent, as text.
- ***Answered*** (open): the reply, as text, the `REASON:` line included. A request that failed
  shows the error in its place.
- A proposal that took more than one request has *Request 1 of 2 · Request 2 of 2* above the folds.
- *Copy* on each block. Text is shown as text: escaped, monospace, wrapped, never rendered.
- A coding agent's request has no single message to show. The view then shows the brief it was
  given and its closing text, and says *The agent read and edited files itself; those steps are not
  recorded.*

The text is served by its own route, one proposal at a time, only when the view is opened. It is
part of no other document, and of no file the app writes or offers to save (section 7).

### 5.5 Requests that gave nothing

A request can end without a combination that is measured. Each is a row of the list in the table's
state *Left out* or *Failed*, with the table's own `why`; the *Gave nothing* card counts the ones
below.

| `nothing.reasons[].kind` | Words | Is |
|---|---|---|
| `unread` | *the answer could not be read* | the reply had no values or no diff that could be applied |
| `outside` | *outside the allowed values* | the values broke a range or a rule of the study before any run |
| `provider` | *the provider did not answer* | an error, a time-out or a refusal from the provider |
| `repeat` | *the same as one already tried* | the answer repeated a combination, also after a second request |
| `capped` | *stopped at the cap* | the reply was cut off by the money that was left |

The builder maps the engine's own records to these five (`reject_reason`, the novelty verdict, the
provider error, the cap stop) and writes the mapping down; a record that fits none is counted under
`unread` with its `why` shown as it is. A combination the AI proposed whose **runs** then failed is
not *gave nothing*: it is a *Failed* row like any other.

### 5.6 The other places

| Place | Becomes | Artboard |
|---|---|---|
| The strip | unchanged. Its state word *Writing changes: 6 of 12* already answers A3 | 1 |
| Overview, *AI so far* | the totals as today (*$0.58 of $1.50 · 20 requests · 58,300 tokens*, *about* before estimated tokens), one line *17 combinations proposed*, the cap's tint and first sentence when `near` or `reached`, the link *What it proposed*. After the run it stays, headed *AI* | 7a |
| The run, *What it cost* | the AI line becomes one line per provider and model, with the cap | 7b |
| Combinations | the column *Proposed by AI* stays, off by default. A chip *Proposed by AI* joins the *Filter* choices. Nothing else changes | |
| The drawer | section 5.3 | 4 |
| The report | a section *What the AI proposed*, after *What it cost*: the *Used* line per provider and model, the counts by state, *Gave nothing* by reason, and a table of the proposals: No., round, what it changed, why, result. No text sent or answered. Absent in a study without AI | 7e |
| *Copy a summary* | one line: *AI: $0.58 of $1.50, 20 requests, 58,300 tokens; 17 combinations proposed.* No reasons, no text sent or answered | |
| `evolvekit study status` | the state line gains the same sentence; `--json` has the keys of section 7 | |
| `evolvekit status` (a run folder) | the `spend` line says requests in place of calls, tokens, and *about* where estimated | |
| The agent skill text (`evolvekit/skills/shared/evolvekit.md`) | the new keys; how to answer *what did the AI propose and why* from the `ai` document; and the rule: never paste text sent or answered into a summary, a report or a message unless the user asks for that proposal's | |

### 5.7 A study without AI, and one that has not asked yet

- **Without AI help:** no AI tab, no *AI so far*, no AI line in *What it cost*, no *Proposed by AI*
  column or chip, no section in the report: as stage 3 left it.
- **With AI help and no request yet** (artboard 7f): the tab shows *The AI has not been asked yet.
  It writes its first changes in round 2.* (the round from the server) and the *Used so far* card at
  zero with the cap.
- **A bake-off** has no search and no AI tab.
- **A run per kind of case:** the group chips choose the kind every tab shows, the AI tab too. Its
  list and *Gave nothing* are the kind's; *Used* shows the kind's figures and one line with the
  run's total, which is what the cap counts per kind (the builder checks whether the cap is per
  kind or per run and words the line to match).

### 5.8 Phone width and dark theme

As the rest of the page (stage 3, section 6.11; artboards 2, 3, 5).

- Below 760 px the three cards come first, in the order *Used so far*, *Right now*, *Gave nothing*;
  then the proposals as cards: number, round and from; the change chips; the sentence, whole; the
  result; *Sent and answered*. The chips scroll sideways. Drawers are full screen. Tap targets are
  at least 44 px. Nothing else scrolls sideways.
- Dark is drawn for itself. No new colour token. The accent is not used on this tab except on the
  checked row when the verdict says *use*.
- The list is a real `<table>` with header cells on a desktop; sorting is announced; every row,
  chip and link is reachable by keyboard with a visible focus.

### 5.9 Words

Stage 3's word list holds. *AI*, *request* and *tokens* are allowed here. New words, each with one
meaning:

| Word | Means |
|---|---|
| proposal | one request to a model that was to write one combination |
| the AI's own words | the reason as the model wrote it, unchecked |
| gave nothing | a request that ended without a combination to measure |
| sent and answered | the exact text of a request and its reply |
| cap | the most money the AI may use in one run |

Not on the page: *operator*, *prompt*, *trace*, *LLM*, *model call*, *candidate*, and stage 3's list.
*Model* is allowed only as part of a provider and model name.

## 6. What is recorded that is not recorded today

Four records are new. Everything else the design shows exists.

**1. The AI's reason** (`ai_reason`).

- The reply's format gains one line before the code or the diff: `REASON: <one sentence>`. The
  protocol's *No explanation outside the code or diff blocks* becomes *except the one REASON line*.
  It is asked of every request that writes a combination (`diff`, `rewrite`, `crossover`, a big
  step, a tree's diff); the coding agent's brief asks it to end with the same line.
- The engine takes the line off before it reads the code or the diff, keeps one line of at most 300
  characters, and writes it on the combination's row in `runs.jsonl` as `ai_reason`. A reply
  without the line is read as today and has `ai_reason: null`; it is never rejected or repeated for
  that, and the page shows *no reason given*.
- The line is in the fixed part of the prompt, so the part that is the same for every request stays
  the same for every request.
- **What it costs.** About 30 tokens of answer per request. On the sizes of the made-up study
  (about 2,400 tokens sent and 450 answered, at $3 and $15 a million) that is about 3 % more money
  per request. **Not measured:** these are estimates; no paid model was called. **Not known:**
  whether asking for a reason first changes what the model proposes. The one measurement of AI help
  (PyVRP, +0.1 %) was made without it and is not repeated by this stage.
- The reason is what the model says it intended. `deltas.py` already records why that is not what it
  did: the page therefore always shows the computed change beside it.

**2. Whether tokens were reported or estimated** (`tokens_from`). `Completion` says whether its
token counts came from the provider; `usage.jsonl` rows gain `tokens_from`: `provider` or
`estimate`. A row without the key counts as `estimate` when its provider is `copilot-cli` and as
`provider` otherwise.

**3. How long a request took** (`seconds`). `usage.jsonl` rows gain `seconds`, measured around the
call. A row without it shows no time.

**4. Which request of a proposal a usage row is** (`attempt`). `usage.jsonl` rows gain `attempt`
(1, 2, …), matching the trace's name (`<id>.json`, `<id>.retry1.json`).

`traces/` is unchanged and is what *Sent and answered* reads.

## 7. Keys to document

Stage 3's rules for every number hold (its section 8): the page computes nothing, a new number is a
new documented key in `docs/app.md`, `docs/reference.md` and the skill text in the same pull
request, and a sentence about the run is written by the server once.

**`GET …/ai?run=&group=`** (new; built in a module of its own beside `app/combinations.py`). It is
served only for a run with AI help.

```
{run, live,
 now:  {writing: {done, of, round}, typical_s, last_answer_s, line} | null,
 used: {usd, cap_usd, requests, tokens_in, tokens_out, tokens, tokens_estimated, line,
        by_model: [{provider, provider_label, model, requests, tokens_in, tokens_out, tokens,
                    tokens_estimated, usd, counts}],            # counts: "money" | "requests"
        cap: {state, line, reached_round}},                     # state: none | room | near | reached
 proposed: {requests, combinations, line},                      # "17 combinations proposed"
 nothing:  {requests, of, reasons: [{kind, words, requests}]},
 counts:   {all, running, full, quick, failed, out},
 reasons_recorded: true | false,
 first_round: 2,                                                # when nothing was asked yet
 checked_line: "The final check checked combination 87, which the search drew.",
 proposals: [{id, n, round, came_from, came_from_start,
              state, why, why_kind, reason, change_pct, measures, on, best, checked,   # the row of `combinations`, as it is
              goals: [{name, label, change_pct, words}],        # a trade-off study: one per goal
              changed: [{name, label, from, to}],               # against the combination it started from
              differs: [name],                                  # against today, as the table
              diff_stat: {added, removed, files},               # a code study
              ai_reason, nothing_kind,
              request: {provider_label, model, kind, attempts, requests, tokens_in, tokens_out,
                        tokens_estimated, usd, seconds, line},  # kind: "reply" | "agent"
              has_exchange}]}
```

- **One source for a row.** A proposal's `state`, `why`, `why_kind`, `change_pct`, `measures`,
  `best` and `checked` are read from the `combinations` document's core, not built again, so the
  tab and the table cannot disagree. `counts` are counts of `proposals` by `state`.
- `used` is `verdict.ai_spent` grown, and is the same object the status route, the verdict document
  and `results` carry as `spent`: `spent` gains `tokens_estimated`, `by_model`, `cap` and
  `proposed`. Every usage row counts (the AI's notes too); `by_model` rows add up to the totals.
- **`cap.state`.** `none`: the provider counts requests. `reached`: the search's stop reason is the
  cap's (`budget.AI_USED_UP`, `budget.max_usd reached`), or the guard has refused a request in this
  run. `near`: at least 80 % of the cap is used. Else `room`. The rule lives beside the guard in
  `budget.py` and nowhere else (decision 4).
- `now` is `null` when the run is not live. `typical_s` is the median `seconds` of this run's
  requests, `null` before the first; `last_answer_s` counts from the last usage row.

**`GET …/ai/exchange?run=&group=&id=&attempt=`** (new): `{id, attempt, attempts, kind, shared:
{text, tokens}, sent, answered, error}` from `traces/`. `shared` is the part of what was sent that
is the same in every request of the run (the system message). It answers only the app's own page
(the launch's key, as every route), is built on request and is not cached to disk. No download
route, no `.csv`, no report and no zip reads it. `404` when the run has no trace for that proposal.

**The `combinations` document** gains, per row, `ai_reason` (so the drawer has it wherever it is
opened) and keeps `by`; `by` is decided by the row's `provider` (section 5.1). The `.csv` gains the
columns `by` and `ai_reason`.

**The verdict document and `results`:** `spent` as above, and `checked_by`: `ai`, `search` or
`null`, with `checked_line`. No other key; nothing in the verdict judges the AI. The schema stays 2.

**The status document** (`status.py`, `evolvekit status`): `spend` gains `requests`,
`tokens_estimated` and `by_model`. Its schema stays as it is.

## 8. What must keep working, and what the engine lane may change

- Everything the stage 3 page does. The AI tab adds; it removes only the one reserved sentence.
- **A run from before this stage** opens: totals as today, the list without *Why*, tokens of a
  Copilot run marked *about*.
- **Stage 2 (search quality)** may change or replace how the search draws combinations. This design
  depends on three things only: a combination's row says which provider and model wrote it (or
  `none`); every request has a usage row; a request that writes a combination has a trace. A new
  way of asking a model that keeps these three appears on the tab without a change here. If stage 2
  lets one request write several combinations, each row keeps its own `came_from` and reason and
  shares the request's figures; `request.shared_with` then names the others (not built now).
- **Stage 1 (trade-offs)** is merged. Section 5.2 says what a trade-off study's rows show.

## 9. The design pack's state

Filled in when the owner has seen the canvas: its address, the artboards' files, and what changed
between the brief and the pictures.

## 10. Constraints

- The app's rules stand: plain HTML, CSS and JavaScript with no build step; nothing from the
  internet; one function per component in `parts.js`; every value escaped; the page uses only the
  JSON API.
- `python tasks.py check` is the gate. New keys and records have tests at the server; the page has
  the screenshot script's pictures in light, dark and phone width.
- The prompt change is covered by tests on the fake provider: with the line, without it, with two
  lines, with a line of 2,000 characters, with the line after the code.
- No paid model is called by the build or its tests.
- Test data is made up. No session asks for the owner's run folders, or for the name of a program,
  a customer or a setting. The made-up library gains what the check needs: `ai-running` with
  reasons, a request that gave nothing and a repeated one; a finished settings study with AI
  (`ai-use`); one on a provider that counts requests with estimated tokens; one whose cap was
  reached.

## 11. Left to the builder

- The exact wording of the `REASON:` instruction, within section 6.
- The mapping of the engine's records to the five kinds of section 5.5.
- Whether a run per kind of case caps per kind or per run, and the line that says so.
- Where the three cards sit between 760 px and 1,100 px.
- The order of work, as long as each pull request leaves the page whole.

## 12. Decisions made in the design session

| # | Decision | By |
|---|---|---|
| 1 | The nine questions of section 3 are the acceptance test. The comparison of AI with the search, the line on whether AI helped, *worth the money* and *what left this computer* are out; the v2 plan's row for stage 4 is changed to say so | owner (ticks, and *A, as ticked*) |
| 2 | The per-provider figures stay on the page after the run, though B5 was skipped: it is the same card | mine, said to the owner, not objected to |
| 3 | An estimated token figure says *about*, though B6 was skipped: A1 would otherwise show a guess as a count | mine, said to the owner, not objected to |
| 4 | *Near the cap* is 80 % of it used | mine |
| 5 | The reason is asked as one `REASON:` line and never enforced | mine |
| 6 | Who proposed a combination is read from its row's provider, not from a list of operator names | mine |
| 7 | *Sent and answered* is shown in the app and nowhere else | mine; the prompt's concern about company code |
| 8 | The checked combination's row says who proposed it (`checked_line`), as a fact and without a judgement, though B4 (*did any of its suggestions win?*) was skipped: the table already shows it by its *Proposed by AI* column | mine; the owner may strike it |
| 9 | Found, not this stage's to change: the cap ends the whole search after its round, even with hours left. The page now says so before it happens | found, reported to the owner |
