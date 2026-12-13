# evolvekit v2, stage 4: AI in the open

13 December 2026 · app lane · design approved by the owner on the canvas (see *The design pack*)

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
- **There is a second cap, in tokens.** Every study started from the app also stops asking the AI at
  1,000,000 tokens (`budget.max_tokens`, the engine's default; `compile` sets only the money cap). A
  provider that counts requests has no money cap, so this is the cap that ends its search, on token
  counts that are partly estimated. When it does, *How it ran* prints the engine's raw reason
  (`verdict.AI_BUDGET_STOPS` does not know it).
- **Money is sometimes worked out, not reported.** A provider that reports no cost is priced from
  the price list (`ledger.price_completion`, `priced_from: "table"`), and a coding agent's request
  that reports none is counted at its limit (`priced_from: "cap"`).
- The exact messages are kept (`traces/<id>.json`) and shown nowhere. They are in neither the study
  zip (`Home.export_study` holds the set-up only) nor *Copy a summary*.

## 2. Goals, non-goals, anti-goals

**Goals**

1. Each of the nine agreed questions (section 3) is answered within two clicks of opening the page.
2. One list of everything the AI proposed in the run on screen: what it changed, its stated reason,
   its result.
3. What the AI has used, per provider and model, while the run is live and after it: money where the
   provider counts money, the provider's own requests where it counts those, tokens; every figure
   that is worked out and not reported marked as one; and the caps, with what happens when one is
   reached.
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

A is built. The owner left the how to the designer and approved it on the canvas.

## 5. The design

### 5.0 The design pack

The pictures are a Claude Design canvas, *evolvekit AI tab v2* (private to the owner); its address
and its state are in section 9. Its source is in the repository at
`docs/superpowers/design/2026-12-13-v2-ai-in-the-open-canvas/`: `canvas.json` and one `*.dc.html` per
artboard, in the tokens and parts of stage 3's canvas. **The canvas decides how things look; this
document decides what they say and where their numbers come from.** Where they disagree, this
document wins and the build log notes it.

| Artboard | File |
|---|---|
| 1 AI tab, running, desktop, light | `Main.dc.html` |
| 2 AI tab, running, desktop, dark | `ai-running-dark.dc.html` |
| 3 AI tab on a phone 390, light | `ai-phone-light.dc.html` |
| 4 One proposal: the drawer, and *Sent and answered* | `one-proposal.dc.html` |
| 5 The caps and the provider: four states of *Used so far*, dark | `cap-states-dark.dc.html` |
| 6 AI tab, finished, desktop, light | `ai-finished-light.dc.html` |
| 7 The other places: Overview's card, *What it cost*, a code study's row, a trade-off study's row, the report's section, nothing asked yet, the reason chips | `other-places.dc.html` |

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
  (`request.asked` says how many times the model was asked; each is counted in what was used).
- The AI's other work (the notes it keeps between rounds and the comparison of texts, where a study
  has them) is counted in what was used and is not a proposal.
- **A request** on this page is one time a model was asked. A provider that counts its own requests
  against a plan (the Copilot CLI) may count one of them as more or less than one: that number is
  the *provider's requests* and is never mixed with the first (section 7).

**Who proposed a combination** is decided by its own record, not by a list of names: a combination
is the AI's when a model was called for it (the row's `provider` is not `none`). The table's `by`
follows the same rule from this stage on, so a search the engine lane changes needs no change here
(decision 6).

For each proposal the page shows three things:

| | Says | From |
|---|---|---|
| What it changed | the settings whose values differ from the combination it started from, as `setting: from → to`; in a code study the lines this proposal added and removed against the combination it started from, and the files | computed from the two combinations, never from the AI's text; in a code study recorded when the change is written (section 6) |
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

- ***Right now*** (live only). While a round's changes are written: *Writing round 5's changes:
  6 of 12 combinations, the AI's among them*, then *a request takes about 34 s · last answer 20 s
  ago*. The count is the strip's and is of all the round's combinations: the engine does not know
  beforehand how many of a round the AI writes, and the page does not guess. While runs are going:
  *Round 5's runs are going. The AI is not being asked.* When no more will be asked: the cap's
  sentence (below).
- ***Used so far*** (*Used* when the run has ended). The big figure is money with its cap
  (*$0.58 of $1.50*) and a thin bar to the cap; for a provider that counts its own requests it is
  those (*14 Copilot requests*) and the bar is the token cap's. Under it one row per provider and
  model: `OpenRouter · claude-sonnet-5 | 20 requests | 58,300 tokens | $0.58`. Under that the cap's
  sentence.
- ***Gave nothing*.** *3 of 20 proposals*, then one line per reason. *Which* turns on *Left out* and
  the reason chip. Absent when every request gave a combination.

**The caps** (artboard 5). A run has up to two: money (`budget.ai.max_usd`), and tokens (the
engine's 1,000,000, for every study). The card's bar and figure are of the one that is nearer, as a
share (`cap.by`); a provider that counts its own requests has the token cap only. One key,
`used.cap.state`, chooses the card's state; the page adds no rule.

| `cap.state` | Card | Says (money; the token cap's sentences name tokens) |
|---|---|---|
| `room` | calm | *At the cap the search stops after its round and the final check follows.* behind an (i) |
| `near` | warning tint | *$1.31 of $1.50.* *When it is reached the search stops after its round. The final check still runs.* |
| `reached` | as finished | *$1.49 of $1.50 · reached in round 9.* *The search stopped after round 9 of 14. The final check followed.* |

A provider that counts its own requests adds one line in every state: *This provider counts requests
against your plan, not money. The AI stops at 1,000,000 tokens.*


`near` is on Overview's *AI so far* card too, as the same tint and the first sentence. The sentences
are the server's (`cap.line`). *The run*'s *How it ran* says when a cap ended a search; from this
stage on it knows the token cap's stop too and words it as the money cap's (*the AI's token cap was
reached*), so the card and *How it ran* never disagree: both read the search's own stop reason.

**Figures that are worked out, not reported.** Such a figure says *about*, wherever it is shown, and
its (i) says why.

| Figure | Is worked out when | The (i) says |
|---|---|---|
| tokens | the provider did not report them for every request | *This provider did not report tokens for every request; the rest are estimated from the text.* |
| money | a request was priced from the price list, or a coding agent's request reported no cost | *This provider did not report what a request cost. It is worked out from the price list in Settings.* or *… A request that reported no cost is counted at its limit.* |

A provider that counts its own requests shows those and no money.

### 5.3 One proposal: the drawer

A row opens the drawer of stage 3 for that combination (artboard 4), with one section added at its
top, ***Proposed by AI***:

- the reason, whole, in quotes, and under it *The AI's own words. Nothing checks them.*;
- *What it changed* against the combination it started from, on the range tried, as the drawer
  draws a change today; then one line *Against today:* with the settings that differ from today's;
- *The request*: `claude-sonnet-5 · 2,587 tokens sent · 451 answered · $0.031 · took 34 s`
  (the provider's requests in place of money where it counts those; *about* before a figure that is
  worked out; *asked twice* when it was repeated; no time for a request the provider did not answer);
- the button *Sent and answered*.

The rest of the drawer is stage 3's, unchanged: the state as a headline with its reason, *Case by
case*, the failed runs' output, *Compare with another*, *Save its settings file*; in a code study the
diff, which is the whole change against today's code and is headed so (*Against today's code*), since
the section above shows this proposal's own step. The same section appears when the drawer is opened from the Combinations table or the chart,
so *Proposed by AI* in the drawer's origin line (today a word) becomes this section.

### 5.4 Sent and answered

A view over the list (a drawer; full screen on a phone), opened by a row's link or the drawer's
button, for one proposal (artboard 4, right).

- Its first line, always: *Stays on this computer. Not in the report, the summary or the study file.*
- ***Sent with every request*** (closed): what is the same for every request of the run (the study's
  description, the settings and their allowed values, the rules), with its size as *about 2,140
  tokens* (no provider reports the size of a part; it is estimated from the text).
- ***Sent for this one*** (open): the rest of what was sent, as text.
- ***Answered*** (open): the reply, as text, the `REASON:` line included. A request that failed
  shows the error in its place.
- A proposal that took more than one request has *Request 1 of 2 · Request 2 of 2* above the folds.
- *Copy* on each block. Text is shown as text: escaped, monospace, wrapped, never rendered.
- A coding agent's request has no single message to show. The view then shows the brief it was
  given (kept with the trace from this stage on, section 6) and its closing text, and says *The
  agent read and edited files itself; those steps are not recorded.*

The text is served by its own route, one proposal at a time, only when the view is opened. It is
part of no other document, and of no file the app writes or offers to save (section 7).

### 5.5 Requests that gave nothing

A proposal can end without a combination that is measured. Each is a row of the list in the table's
state *Left out* or *Failed*, with the table's own `why`; the *Gave nothing* card counts proposals
by the kinds below.

| `nothing.reasons[].kind` | Words | Is |
|---|---|---|
| `unread` | *the answer could not be read* | the reply had no values or no diff that could be applied |
| `outside` | *outside the allowed values* | the values broke a range or a rule of the study before any run |
| `provider` | *the provider did not answer* | an error, a time-out or a refusal from the provider |
| `repeat` | *the same as one already tried* | the answer repeated a combination, also after a second request |
| `capped` | *stopped at the cap* | the reply was cut off by the money that was left |
| `unasked` | *the AI could not be asked* | nothing was sent: the code could not be prepared, or no time was left for the agent |

The builder maps the engine's own records to these six (`reject_reason`, the novelty verdict, the
provider error, the cap stop) and writes the mapping down; a record that fits none is counted under
`unread` with its `why` shown as it is. A combination the AI proposed whose **runs** then failed is
not *gave nothing*: it is a *Failed* row like any other.

### 5.6 The other places

| Place | Becomes | Artboard |
|---|---|---|
| The strip | unchanged. Its state word *Writing changes: 6 of 12* already answers A3 | 1 |
| Overview, *AI so far* | the totals as today (*$0.58 of $1.50 · 20 requests · 58,300 tokens*, *about* before a figure that is worked out), one line *17 combinations proposed*, the cap's tint and first sentence when `near` or `reached`, the link *What it proposed*. After the run it stays, headed *AI* | 7a |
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
- **With AI help and no request yet** (artboard 7f): the tab shows *The AI has not been asked yet.*
  and the *Used so far* card at zero with the cap. It names no round: no rule says in which round
  the AI is first asked.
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

Five records are new, and one sentence of the verdict is mended. Everything else the design shows
exists.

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
call. A row without it shows no time. A request the provider did not answer writes no usage row
today and still writes none (a row would count against the cap's rule, which this stage does not
touch); it has no time on the page.

**4. A code study's own step** (`step`). A combination's row in `runs.jsonl` gains
`step: {added, removed, files}`: the lines its change added and removed against the combination it
started from, counted when the change is written (`deltas.diff_stat` on the two). The table's
`diff_stat` stays what it is, the whole change against today's code. A row without `step` shows a
muted dash under *What it changed*, never `diff_stat` in its place.

**5. The agent's brief.** A coding agent's trace gains the text of the brief it was given
(`meta.brief`), copied when the trace is written, so *Sent and answered* does not depend on the
run's working folder.

**Mended:** `verdict.AI_BUDGET_STOPS` learns the token cap's stop reason, so *How it ran* words it
instead of printing the engine's line. No rule changes.

`traces/` is otherwise unchanged and is what *Sent and answered* reads. Which request of a proposal
a trace is, it already says (`meta.attempt`, `<id>.retry1.json`).

## 7. Keys to document

Stage 3's rules for every number hold (its section 8): the page computes nothing, a new number is a
new documented key in `docs/app.md`, `docs/reference.md` and the skill text in the same pull
request, and a sentence about the run is written by the server once.

**`GET …/ai?run=&group=`** (new; built in a module of its own beside `app/combinations.py`). It is
served only for a run with AI help.

```
{run, live,
 now:  {writing: {done, of, round}, typical_s, last_answer_s, line} | null,
 used: {usd, usd_estimated, cap_usd, asked, plan_requests, requests,
        tokens_in, tokens_out, tokens, tokens_estimated, line,
        by_model: [{provider, provider_label, model, work, asked, plan_requests,
                    tokens_in, tokens_out, tokens, tokens_estimated, usd, usd_estimated, counts}],
                                                                # work: "changes" | "notes" | "texts"; counts: "money" | "requests"
        cap: {state, by, line, reached_round,                   # state: room | near | reached; by: "money" | "tokens"
              limits: [{kind, used, of, estimated}]}},
 proposed: {proposals, combinations, line},                     # "17 combinations proposed"
 nothing:  {proposals, of, reasons: [{kind, words, proposals}]},
 counts:   {all, running, full, quick, failed, out},
 reasons_recorded: true | false,
 checked:  [{n, by, decision}], checked_line,                   # every checked combination of this document
 proposals: [{id, n, round, came_from, came_from_start,
              state, why, why_kind, reason, change_pct, measures, on, best, checked,   # the row of `combinations`, as it is
              goals: [{name, label, change_pct, words}],        # a trade-off study: one per goal
              changed: [{name, label, from, to}],               # against the combination it started from
              differs: [name],                                  # against today, as the table
              step: {added, removed, files},                    # a code study
              ai_reason, nothing_kind,
              request: {provider_label, model, kind, asked, plan_requests, tokens_in, tokens_out,
                        tokens_estimated, usd, usd_estimated, seconds, line},  # kind: "reply" | "agent"
              has_exchange}]}
```

- **One source for a row.** A proposal's `state`, `why`, `why_kind`, `change_pct`, `measures`,
  `best` and `checked` are read from the `combinations` document's core, not built again, so the
  tab and the table cannot disagree. `counts` are counts of `proposals` by `state`.
- **Three counts, three names.** `asked` is how many times a model was asked: the usage rows that
  are not a comparison of texts, plus the proposals whose request the provider did not answer
  (their rows say so; they have no usage row). `plan_requests` is what a provider that counts its
  own requests reported, summed; `null` for every other provider. `proposals` counts rows of the
  list. The page says *requests* for `asked`, *Copilot requests* (the provider's name) for
  `plan_requests`, and *proposals* for the third. `requests` keeps today's meaning for older
  readers of the route (the number of usage rows, or for the Copilot CLI its plan requests) and the
  page stops showing it.
- `used` is `verdict.ai_spent` grown, and is the same object the status route, the verdict document
  and `results` carry as `spent`: `spent` gains every key above that it lacks. Every usage row
  counts in `used`, the AI's notes and the comparison of texts too, each under its own `work`, so
  `by_model` rows add up to the totals. Only the rows of a proposal's own requests count in its
  `request`.
- **Worked out or reported.** `tokens_estimated` is true when any row counted has `tokens_from:
  "estimate"`; `usd_estimated` when any has `priced_from` other than `provider`. A run on providers
  of both kinds (money and own requests) shows both figures; `counts` is per row of `by_model`.
- **`cap`.** `limits` has the money cap (absent when no row counts money) and the token cap.
  `by` is the limit with the larger share used. `reached`: the search's stop reason is a cap's
  (`budget.AI_USED_UP`, `budget.max_usd reached`, `budget.max_tokens reached`), or the guard has
  refused a request in this run. `near`: what is left of a limit is less than three times what the
  guard keeps back for one request (`BudgetGuard`: the largest request so far, or the first
  request's allowance), or 80 % of it is used, whichever comes first. Else `room`. The rule lives
  beside the guard in `budget.py` and nowhere else (decision 4).
- `now` is `null` when the run is not live. `now.writing` is the strip's own count
  (`status.writing`) with the round. `typical_s` is the median `seconds` of this run's requests,
  `null` before the first; `last_answer_s` counts from the last usage row.
- `checked` lists every combination the final check has decided in the run and kind of case this
  document is of (one, or a trade-off study's picks), each with who proposed it; `checked_line`
  says it in one sentence. Both are absent until the verdict decides.

**`GET …/ai/exchange?run=&group=&id=&attempt=`** (new): `{id, attempt, attempts, kind, shared:
{text, tokens}, sent, answered, error}` from `traces/` (`shared.tokens` is estimated from the text
and shown with *about*). `shared` is the part of what was sent that
is the same in every request of the run (the system message). It answers only the app's own page
(the launch's key, as every route), is built on request and is not cached to disk. No download
route, no `.csv`, no report and no zip reads it. `404` when the run has no trace for that proposal.

**The `combinations` document** gains, per row, `ai_reason` (so the drawer has it wherever it is
opened) and keeps `by`; `by` is decided by the row's `provider` (section 5.1). The `.csv` gains the
columns `by` and `ai_reason`.

**The verdict document and `results`:** `spent` as above, and `checked_by` (`ai`, `search`), on a
trade-off study per pick and on a run per kind of case per kind, where each already has its own
document. No other key; nothing in the verdict judges the AI. The schema stays 2.

**The status document** (`status.py`, `evolvekit status`): `spend` gains `asked`, `plan_requests`,
`tokens_estimated`, `usd_estimated` and `by_model`. Its schema stays as it is.

## 8. What must keep working, and what the engine lane may change

- Everything the stage 3 page does. The AI tab adds; it removes only the one reserved sentence.
- **A run from before this stage** opens: totals as today, the list without *Why*, tokens of a
  Copilot run marked *about*.
- **Stage 2 (search quality)** may change or replace how the search draws combinations. This design
  depends on three things only: a combination's row says which provider and model was to write it
  (or `none`); every request that was answered has a usage row; a request that was to write a
  combination has a trace. A new
  way of asking a model that keeps these three appears on the tab without a change here. If stage 2
  lets one request write several combinations, each row keeps its own `came_from` and reason and
  shares the request's figures; `request.shared_with` then names the others (not built now).
- **Stage 1 (trade-offs)** is merged. Section 5.2 says what a trade-off study's rows show.

## 9. The design pack's state

The canvas is <https://claude.ai/artifact/VzRnG4aSsGgFxXNKZnGSMJ> (private to the owner), drawn by
an Opus agent from a written brief and the stage 3 canvas's source. **Approved by the owner on
13 December 2026** (*Approve*).

Where the pictures and this document differ, this document wins:

- The canvas draws one money cap. The token cap (section 5.2) has no artboard: on 5d its sentence
  stands, its bar does not.
- *About* before money that is worked out has no artboard; it follows the tokens' pattern on 5d.
- On artboard 7c a code study's `+6 −2 lines in 1 file` is the proposal's own step (section 6), and
  the drawer's diff is headed *Against today's code*.
- The link *Sent and answered* stands under the sentence in the *Why* cell on a desktop and at the
  foot of a card on a phone.
- Numbers that disagree between artboards (round 5 has five rows where the strip says six changes
  are written) are examples; the build's fixture decides.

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
  (`ai-use`); one on a provider that counts its own requests, with estimated tokens; one priced from the price
  list; one whose cap is near and one whose cap was reached; and the code study with `step` and an
  agent's brief.

## 11. Left to the builder

- The exact wording of the `REASON:` instruction, within section 6.
- The mapping of the engine's records to the six kinds of section 5.5.
- Whether a run per kind of case caps per kind or per run, and the line that says so.
- Where the three cards sit between 760 px and 1,100 px.
- The order of work, as long as each pull request leaves the page whole.

## 12. Decisions made in the design session

| # | Decision | By |
|---|---|---|
| 1 | The nine questions of section 3 are the acceptance test. The comparison of AI with the search, the line on whether AI helped, *worth the money* and *what left this computer* are out; the v2 plan's row for stage 4 is changed to say so | owner (ticks, and *A, as ticked*) |
| 2 | The per-provider figures stay on the page after the run, though B5 was skipped: it is the same card | mine, said to the owner, not objected to |
| 3 | A figure that is worked out says *about*, though B6 was skipped: A1 would otherwise show a guess as a count. This holds for money too (the price list; an agent's request counted at its limit) | mine; for tokens said to the owner and not objected to |
| 4 | *Near the cap* follows the guard: less than three requests' worth left, or 80 % used, whichever comes first | mine |
| 5 | The reason is asked as one `REASON:` line and never enforced | mine |
| 6 | Who proposed a combination is read from its row's provider, not from a list of operator names | mine |
| 7 | *Sent and answered* is shown in the app and nowhere else | mine; the prompt's concern about company code |
| 8 | The checked combination's row says who proposed it (`checked_line`), as a fact and without a judgement, though B4 (*did any of its suggestions win?*) was skipped: the table already shows it by its *Proposed by AI* column | mine; kept by the owner (*keep line*) |
| 9 | Found, not this stage's to change: the cap ends the whole search after its round, even with hours left. The page now says so before it happens | found, reported to the owner |
| 10 | Found, not this stage's to change: every study started from the app has a second cap of 1,000,000 tokens, which on the Copilot CLI is counted on partly estimated tokens and is the only cap. The page shows it; *How it ran* is mended to word its stop | found, reported to the owner |
| 11 | *Request* means one time a model was asked; a provider's own count of requests is a second figure with the provider's name; *Gave nothing* counts proposals | mine, from the builder check |
| 12 | *Right now* repeats the strip's count of the round's combinations and predicts nothing: the engine does not plan a round's AI requests beforehand | mine, from the builder check |
| 13 | A code study's *What it changed* is the proposal's own step, recorded when written; the table's `diff_stat` stays the whole change against today | mine, from the builder check |
| 14 | A request the provider did not answer still writes no usage row | mine: a row would count against the cap's rule |
| 15 | The canvas *evolvekit AI tab v2* is the look | owner (*Approve*) |
| 16 | A fresh reader checked this document as a builder would; its seven questions were settled in the text (decisions 3, 4 and 10 to 14, the agent's brief, the checked picks) | mine |
