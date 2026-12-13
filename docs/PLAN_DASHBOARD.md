# Plan: a dashboard ready to show

The dashboard works, but its best parts are hard to see: the agent working live, a person approving the money, and the agent improving itself. This plan changes its layout, look and wording so that a recruiter or a client understands the product in a minute, and an engineer can still open every detail.

The brand stays: its name, fonts and colors. What the product does stays too. The only new backend work is knowing when the agent started on a claim.

## What exists today

Found on the end-to-end stand-ins with invented data, at 1440 by 900.

- **The queue page buries the queue.** Eight status cards, a form and the dispatch's table come first. The claims start about 1,300 pixels down, and a dispatch's claims show in both tables.
- **Running claims look idle.** A claim in progress shows "Not yet" and "0s", because `agent/harness.py` records the time worked only when it ends.
- **The claim page opens with an id.** The summary is in the third panel, the customer's name shows only among the travelers, and the agent's activity is a long list in which every step looks the same.
- **Wide tables are cut off.** The Scoreboard's loses 12 pixels, an evaluation's 27, and 199 with the Copilot open.
- **The Copilot squeezes the header,** and the handler's name moves from the header to the Copilot's foot.
- **Too much color.** "Decided", "Approved" and the main button are all solid green. White on Raspberry (3.6:1) and on Cerulean (4.0:1) is under the 4.5:1 that small text needs.

## Decisions

### 1. Three pages in the navigation

| Page | Address | What it holds |
|---|---|---|
| Claims | `#/`, `#/claims/CLM-1001` | The queue and each claim |
| Performance | `#/performance`, `#/performance/8` | Today's Scoreboard and each evaluation |
| Agent | `#/agent/improvement`, `#/agent/versions` | Today's Improvement and Configuration, as tabs |

Settings (`#/settings`) opens from a menu under the handler's name, with the appearance and Sign out. The old addresses go, with no redirects.

The Copilot tells handlers which page to use, so its instructions and tools change in the same phase.

### 2. The header never moves, and the Copilot sits below it

- The header takes the full width, stays at the top, and always shows who is signed in.
- A labeled Copilot button in the header opens and closes it, in place of the floating tab.
- The Copilot is open by default, 23rem wide, beside the page. At 1200 pixels or narrower it starts closed and opens over the page.
- The browser still remembers the handler's choice.

With the Copilot open at 1440 pixels, a page has about 1,000. Every table must fit that.

### 3. The Claims page: what needs you, then one table

From top to bottom:

1. **A banner**, only when payouts are held: "3 payouts need a sign-off, $7,140.00 held", with Review, which opens the first.
2. **The dispatch strip.** While one runs: a progress bar, "7 of 14 done, 3 working", the time so far, the model cost and Stop. Once it ends: what was approved, declined and referred, with Resume if claims are left. Details opens the rest of the summary `docs/SPEC.md` asks for.
3. **Tabs with counts, in place of the cards.** Every claim is in exactly one tab besides All:

| Tab | Claims | Shown |
|---|---|---|
| All | Every claim | Always |
| Needs you | Waiting for sign-off, left for a handler | Always |
| Working | In progress | Always |
| Waiting | Waiting | Always |
| Decided | Approved or declined | Always |
| Referred, Sent back, Stopped | Each by its name | Above zero |

Together the tabs cover everything the Copilot lists when asked "What needs me today?" (`agent/copilot/needs.py`). "Latest dispatch", on the strip, filters the table to that dispatch's claims.

4. **One table**, in the order the claims arrived, with two-line rows:

| Column | Shows |
|---|---|
| Claim | Its type's icon, the summary, then the customer, type and id |
| Claimed | The amount |
| Status | A dot and a word |
| Decision | A tag, and the payout for an approval |
| Time | For the latest dispatch's claims; it counts up while the agent works |
| Action | Review, Stop or Resume, whichever applies |

Start dispatch is the page's one main button. It opens a dialog with today's two numbers.

### 4. The claim page: the claim, the decision, the agent's work

- **The title** is the claim's summary, with the customer, the id, the amount claimed and the dates under it.
- **On the left:** the decision and its calculation, with sign off and send back in the same panel; then the claim and its documents.
- **On the right:** the agent's timeline, then its sources, then the policy.

The timeline groups the recorded steps into stages. Nothing is hidden: each stage opens to its tool calls, results and lookups as they were recorded.

| Stage | From |
|---|---|
| Security check | The `check` step |
| Read the claim | `get_claim`, `get_policy`, `get_claim_history` |
| Checked the rules | `lookup` steps, with the sections read |
| Recalled earlier claims | `memory_search` |
| Calculated the payout | `calculate_payout` |
| Decided | `record_decision` and the decision's record |
| Refused | `refusal`, with who refused. Always open |
| Stopped, Problem | `stopped`, `error`. Always open |
| Sent back, Signed off, Paid | The claim's record, with the handler's name |
| Saved to memory | `memory_save` |

- Steps that follow each other in the same stage share one entry. An agent that goes back to the rules gets a second entry, so the order stays true.
- A tool's name may carry the Gateway's prefix (`<target>___<operation>`). The grouping reads the operation.
- A message from the agent belongs to the stage it came in.
- A claim the security check referred shows that stage in red and open, with the reason. Its decision names the check as its maker, so existing records work.
- Entries show the clock time, and the date when the day changes. The panel's head shows the time worked and the model cost.
- `docs/SPEC.md` asks for a Context used panel: each file once, with its system, owner and review date. It stays, as "Sources", closed until opened.

### 5. Performance: five measures, misses first

- **At the top:** the latest finished evaluation, with each measure's change from the one before it on the same set and size.
- **The measures:** accuracy, straight through, cost of mistakes, explanation grade and model cost per claim. We had agreed on four. Straight through joins them because it is the pilot's first success criterion.
- **The table:** those five, the time per claim, the set, the model and the status. An evaluation's other measures and its N are in one line of details on its own page.
- **An evaluation** opens on its misses, or on every claim if there are none. A row shows the handler's answer beside the agent's, and opens to the reason, the grade, the cost and the time.
- New evaluation is a button that opens a dialog.

### 6. Agent: the proposal, then the proof

- **Improvement:** the open round, the chart, the rounds so far as one line each, then the recipe.
- **The stepper** goes from seven steps to four: Evaluate, Propose, Your approval, Verdict. A recipe waiting for approval comes after the verdict, under its own heading.
- **Approve and Reject** stay in view below the diff.
- **The chart** becomes two, each with one axis: accuracy, and grade below it. A line joins the versions that were kept. A version rolled back is a hollow point off the line.
- **Versions:** the list first. The current instructions are closed until opened, and shown as formatted text.

### 7. The look

`docs/BRAND.md` rules out some of what we agreed, so phase 1 changes it first:

| `docs/BRAND.md` today | Becomes |
|---|---|
| Panels have no outline | Panels have a thin outline on all four sides |
| Dark mode: page `#04232E`, black panels | Page `#061F29`, panels `#0C2F3B` |
| Numbers in JetBrains Mono | Amounts, times and counts in Instrument Sans with tabular figures. JetBrains Mono for ids, tool calls, code and diffs |
| White text on Cerulean and Raspberry | Tinted tags, below. Solid Raspberry darkens to `#C4204A` for buttons that can't be undone |

Instrument Sans has tabular figures: ten of any digit measured the same width.

**Color means something, or isn't there:**

| Color | Means | Light: text on tint | Dark: text on tint |
|---|---|---|---|
| Blue | The agent is working | `#0B5C78` on `#DCEFF6`, 6.3:1 | `#8AD4EC` on `#0F4459`, 6.4:1 |
| Amber | A person is needed | `#7A4B00` on `#FFF1D1`, 6.6:1 | `#FFD685` on `#473A1C`, 8.1:1 |
| Green | Approved, paid, kept | `#05664D` on `#DCF7EF`, 6.2:1 | `#5EE8C2` on `#0F4540`, 7.1:1 |
| Red | Declined, failed, refused, rolled back | `#A31236` on `#FDE4EA`, 6.5:1 | `#FFA3B7` on `#4D2233`, 7.0:1 |
| Grey | Waiting, stopped, finished | `#4A6B77` on `#E9EFF1`, 4.9:1 | `#B4C7CD` on `#1B414D`, 6.3:1 |

- A status is a dot and a word. Only a decision or a verdict gets a tinted tag, and a referral's is amber.
- Each view has at most one Sea Green button. Other buttons are outlined or plain.
- Sizes: page title 28px, section 18px, text 15px, small 13px. Spacing in steps of 8px.
- Instrument Serif is only in the logo and the Copilot's greeting.
- Every control shows a clear outline when reached by keyboard.

**Formats:**

- Dates as Jul 20, 2026.
- A claim's money keeps its cents, such as $1,250.00.
- Model costs show two decimals, "under $0.01" below a cent and $0.00 when free, with the exact cost on hover.
- A model shows without its provider, as `gpt-6-luna`, with its full id on hover. Prettier names would need a list to maintain, and `MODEL_NAME` can be any model.

**Motion only where work happens:** a pulsing dot, the running time, the progress bar and a new timeline entry sliding in. All of it stops when the computer asks for reduced motion.

### 8. Icons from Lucide

`lucide-react` (ISC license, works with React 19, only the icons used are bundled) replaces the set drawn by hand in `copilot/Icons.tsx`. One module, `icons.tsx`, says which icon stands for what.

| For | Icons |
|---|---|
| Claim types | Baggage `luggage`, baggage delay `baggage-claim`, trip delay `clock`, cancellation `calendar-x`, interruption `undo-2`, medical `stethoscope`, passport `id-card` |
| Decisions | Approved `check`, declined `x`, referred `user-round-search` |
| Navigation | Claims `inbox`, Performance `chart-column`, Agent `bot`, Copilot `sparkles` |
| Actions | Start `play`, stop `square`, resume `rotate-cw`, sign off `signature`, send back `reply` |
| Timeline | Check `shield-check` or `shield-alert`, read `file-text`, rules `book-open`, memory `brain`, calculate `calculator`, paid `banknote`, waiting `hand`, problem `triangle-alert` |

- An icon is there to help someone recognize or scan. Headings, measures, table heads and form labels have none.
- `sparkles` is only ever the Copilot, and `bot` only the claim agent.
- 16px beside text, 20px in the navigation. A claim's type sits in a soft 36px square.
- A button with only an icon has a tooltip and a name for screen readers.

### 9. Knowing when the agent started

The agent tells the app when it starts a stretch of work, at the top of `run_graph` in `agent/harness.py`. That one place covers a new claim, one carried on and one resumed.

- **One new table,** `work_started`: `claim_id` (key) and `started_at`. Recording the finished work period deletes the row.
- It's a table and not a column because `metadata.create_all` adds missing tables but never columns. **No reseed is needed.** On Lambda the app never creates tables, so start it once on the laptop against the same database first, as for `claim_stops`.
- A crash leaves the row behind. It counts only while the claim is in progress, and the next start replaces it.
- Evaluations' claims record it too, since they run through the same code.

| Method and path | Who | What it does |
|---|---|---|
| `POST /api/claims/{id}/work-started` | Agent's key | Records that the agent has started on a claim |
| `GET /api/claims/{id}/work` | Handler | When the agent started, if it's working now, and the claim's time and model cost so far |

`GET /api/claims/{id}` doesn't change, because it is also the claim agent's tool. Neither new route joins the Gateway's operations. **The backend and the agent must be deployed together,** the backend first.

### 10. A basic phone layout

Recruiters may open the live link on a phone, so every page fits a screen 390 pixels wide: no page scrolls sideways, and nothing is cut off.

- The navigation moves to a row of its own below the logo, and the Copilot opens over the whole screen.
- The claims table becomes a list of cards. Other wide tables scroll inside their panels.
- Panels that sit side by side stack.

## Modules

| Module | Change |
|---|---|
| `dashboard/src/styles.css` | The tokens and shared pieces only. Each area's rules move to a file of its own, as `copilot/copilot.css` is |
| `icons.tsx` (new) | Every icon and what it stands for. `copilot/Icons.tsx` goes |
| `format.ts` | Dates, model costs and model names |
| `StatusBadge.tsx` | `Status` (a dot and a word) and `Tag` |
| `App.tsx`, `Header.tsx` (new), `UserMenu.tsx` (new) | The routes; the header; the menu, with the appearance |
| `copilot/Sidebar.tsx`, `remembered.ts` | Below the header; open by default when there is room |
| `ClaimsPage.tsx`, `ClaimTable.tsx` (new), `claimTabs.ts` (new) | The page; the table; which claims are in which tab. `ClaimsPage.tsx` is renamed from `QueuePage.tsx` |
| `DispatchStrip.tsx` (new), `StartDispatch.tsx` | Takes over from `RunPanel.tsx` and `StatusCards.tsx`, which go; the form in a dialog |
| `HeldPayouts.tsx`, `StartDialog.tsx`, `RunningTime.tsx`, `records.ts` (new) | The banner; a page's main button with its dialog; a time that counts up; the records' types, out of `api.ts` |
| `ClaimPage.tsx`, `DecisionPanel.tsx`, `SignOff.tsx` | The new order; sign-off within the decision |
| `stages.ts` (new), `Timeline.tsx`, `RecordedStep.tsx` (new), `ClaimDetails.tsx` (new) | Steps into stages, with no rendering; showing them, renamed from `Activity.tsx`; one step; the claim and the policy. `stages.ts` is not `timeline.ts`, which Windows and macOS can't tell from `Timeline.tsx` |
| `Sources.tsx` | The closed Sources panel, renamed from `ContextUsed.tsx` |
| `PerformancePage.tsx`, `EvaluationPage.tsx`, `measures.ts` | Renamed from `ScoreboardPage.tsx`; the five measures and their change |
| `MeasureCards.tsx`, `ScoredClaims.tsx` (new) | The five measures with their changes; an evaluation's claims, out of `EvaluationPage.tsx` |
| `roundSteps.ts`, `Instructions.tsx` (new) | Which of the four steps a round is in; an agent's instructions as formatted text |
| `AgentHeader.tsx` (new), `ImprovementPage.tsx`, `VersionsPage.tsx` | The title and tabs, and what each tab holds. `VersionsPage.tsx` is renamed from `ConfigurationPage.tsx` |
| `RoundPanel.tsx`, `RoundList.tsx`, `VersionChart.tsx` | Four steps; one line a round; two charts |
| `SignInPage.tsx`, `PageState.tsx` (new) | The split page; loading, or why a page can't show |
| `backend/tables.py`, `usage_records.py` (new), `routers/usage.py`, `run_records.py`, `claim_records.py` | `work_started`, its routes, and `working_since` on a run's claims |
| `agent/api.py`, `harness.py` | Saying that work has started |
| `agent/copilot/instructions.md`, `tools.py` | The pages' new names |

## Phases

Each phase leaves the dashboard working and consistent, so the work can stop after any of them.

### Phase 1: the look

- [x] `docs/BRAND.md` has the changes in decision 7, and `docs/TECH_STACK.md` names `lucide-react`
- [x] A unit test reads the colors from `styles.css` and finds every text and background pair in decision 7 at 4.5:1 or more, in light and dark
- [x] Every claim status, run status, decision, version status and round status still shows a color and a word
- [x] Format tests cover a date, a cost of zero, under a cent and over, and a model id with and without a provider
- [x] A test finds `lucide-react` imported only in `icons.tsx`
- [ ] `copilot/Icons.tsx` is gone. Nothing uses it any more; a person has to delete it
- [x] With reduced motion on, nothing animates
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 2: the header, the pages and the Copilot

- [x] The navigation has Claims, Performance and Agent, and marks the right one on every address in decision 1
- [x] The menu shows the name and role, opens Settings, changes the appearance and signs out. It works by keyboard and closes on Escape
- [x] The header's size and place are the same with the Copilot open and closed, and nothing in it wraps at 1280 pixels
- [x] At 390 pixels wide, the header shows the logo, the pages, the Copilot button and the menu, and the page doesn't scroll sideways
- [x] With nothing remembered, the Copilot is open at 1440 pixels and closed at 1200. A choice made survives a reload
- [x] The Copilot's instructions and tools name the new pages, and `agent/tests/copilot/` checks for them
- [x] No page name that has gone is left in `dashboard/`, `agent/` or `e2e/`
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 3: the Claims page

- [x] With a stub model, a claim being worked has `working_since`; once its work ends it has none, and its time is recorded as before
- [x] After a crash, the claim's next start replaces the old time. A claim that isn't in progress never shows one
- [x] An existing database without `work_started` gets the table on start, with its records unchanged
- [x] The new routes refuse the wrong caller, and neither is among the Gateway's operations
- [x] Every status and decision falls in exactly one tab, and the tabs' counts add up to All
- [x] The banner's count and total match the held claims, and it's gone when there are none
- [x] A handler who can't sign off sees the banner without being told that they can
- [x] A claim in progress shows a time that counts up between polls
- [x] The strip shows a running, stopping, stopped and finished dispatch, and Details has every part of the summary in `docs/SPEC.md`
- [x] Starting, stopping and resuming work as before in the end-to-end tests
- [x] At 1440 by 900 with the Copilot open, at least six claims show without scrolling, and the table isn't cut off
- [x] At 390 pixels wide, the claims show as cards with their status and action
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 4: the claim page

- [x] Tests of `stages.ts` cover every kind of step, names with and without the Gateway's prefix, a return to an earlier stage, a claim sent back and decided again, and one stopped and resumed
- [x] Every recorded step can be reached from the timeline: none is dropped
- [x] A refusal, a problem and a flagged security check are open and red without a click
- [x] A claim signed off by Dana ends with who signed off, the payment and the times
- [x] Sources lists each file once, with its system, owner and review date
- [x] At 1440 by 900 with the Copilot open, a held claim shows its title, its payout, the Sign off button and the start of the timeline without scrolling
- [x] An opened stage stays open when the page polls
- [x] Signing off and sending back work as before, for Dana and for a handler who can't
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 5: Performance and Agent

- [x] The change beside each measure is from the last finished evaluation of the same set and size. The first one shows none
- [x] A change for the better is green whichever way the number moved, so a lower cost is green
- [x] An evaluation opens on its misses, or on all its claims when there are none
- [x] Every measure in `docs/SPEC.md` is still on the evaluation's page
- [x] No table is cut off at 1440 pixels with the Copilot open, or at 1280 with it closed
- [x] Each round stage maps to the right one of the four steps, a recipe waiting for approval included
- [x] The charts show versions that are current, kept, rolled back and being tried, and screen readers still get the figures as a table
- [x] Approve and Reject are in view while a long diff scrolls, and still ask for confirmation
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 6: signing in, the documents and a last look

- [x] The sign-in page has the form on one side. The other says "AI agents decide travel claims. People stay in charge of the money.", with three lines: decides routine claims, waits for a person's sign-off, improves with approval
- [x] Empty, loading and error states on every page follow the new look
- [x] `docs/SPEC.md` (the page names, the tabs, Sources and the measures' places), `docs/CODE_STANDARDS.md` (the module list), `docs/TECH_STACK.md`, `docs/STATUS.md` and the docs that send readers to a renamed page are up to date. Earlier plans stay as they were
- [x] Every page is checked in light and dark, with the Copilot open and closed, at 1440 by 900 and 1280 by 800, through the Playwright MCP server on the end-to-end stand-ins. Done with Playwright scripts in place of the MCP server
- [x] At 390 pixels wide, no page scrolls sideways
- [x] `npm run check` passes
- [ ] **Live, on the free model in `.env`, with no reseed.** You sign in by hand. One dispatch of at most 5 claims: the time counts up on claims in progress, and one claim's timeline fills in while it's worked
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

One commit at the end of each phase. Nothing is pushed or deployed.

## Not included

- **Screenshots, the video and data to show in them.** You will make these once the work is done.
- **More than a basic phone layout.** Pages fit a phone, but they are designed for a desk.
- **New abilities** for the agents or the Copilot.
- **Sorting and searching the claims table.** The tabs are enough for 26 claims.

## Known gaps

- **Referred claims stay in their tab.** The dashboard has no way for a handler to settle one, so they aren't counted under Needs you. The Copilot does list them when asked what needs a handler.
- **Free models cost $0.00,** so a dispatch on one shows no cost to speak of.
