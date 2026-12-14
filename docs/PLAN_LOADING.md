# Plan: show that the dashboard is working

The app looks frozen after many clicks, and pages load as one line of text. This plan makes every button that waits for the backend say so, and gives each page a gray outline of what is coming.

Only the dashboard changes. The backend, the agents and the database stay as they are.

## What exists today

Found by reading the code. How long each request takes has not been measured.

- **Most buttons show nothing while they wait.** Sign off, Send back, Start dispatch and Start evaluation look the same until the answer arrives, and can be clicked twice. A start waits for the agent to answer: up to 10 seconds on a laptop (`backend/agent_transport.py`).
- **Some dialogs close at once.** Start a round, Stop round, Approve, Reject and Save settings then show nothing until the answer arrives.
- **Stop and Resume only dim.** They become clickable again, under the old label, before the page has read the claim's new status.
- **The claim page says something untrue while it loads.** "The agent has not worked on this claim yet" shows until the steps arrive.
- **The claim page jumps.** The policy arrives after the claim and pushes the timeline down.
- **Show changes seems to do nothing.** On Versions, and for the improver's recipe, the panel opens below the table, which can be off the screen.

## Decisions

### 1. One button that shows it is busy

`BusyButton` is used wherever a click waits for the backend. While it waits:

- a spinner takes the icon's place, and the label says what is happening
- it can't be clicked again, and neither can the other answer to the same question, such as Send back while signing off
- it keeps its color rather than fading, so busy doesn't look like disabled
- it stays busy until the page has read the new data, so the old label never comes back for a moment

If the request fails, the button returns to normal and the reason shows beside it, as today.

| Button | While it waits |
|---|---|
| Sign in, Sign out | Signing in, Signing out |
| Sign off, Send back | Signing off, Sending back |
| Start dispatch, Start evaluation | Starting |
| Stop, Resume, on a claim or a dispatch | Stopping, Resuming |
| Start a round, Stop round | Starting, Stopping |
| Approve, Reject | Approving, Rejecting |
| Save settings | Saving, then "Saved" beside the button |
| The Copilot's Send | Sending |
| The Copilot's Sign off and pay, Cancel | Signing off, Canceling: only the one clicked spins |
| Show changes, Show recipe | Loading, then the page scrolls to the panel |

Tabs, menus, links and opening a dialog are instant, so they stay as they are.

### 2. A dialog stays open until the answer arrives

Every dialog that confirms an action closes only when it succeeds. A failure shows inside the dialog, with what was typed still there. Cancel and Escape do nothing while the request is on its way, because the request can't be taken back.

### 3. Skeletons in the shape of the page

While a page loads for the first time, its title is in place and gray blocks stand where the content will be.

| Page | Skeleton |
|---|---|
| First load, before we know who is signed in | The header's bar and an empty page |
| Claims | The tabs and six rows |
| A claim | The decision, the claim, the policy and the timeline |
| Performance | Five measures and the table's rows |
| An evaluation | Five measures and the table's rows |
| Agent | A panel for the round and one for the charts; the table's rows on Versions |
| Settings | The form's panel |
| The Copilot | Earlier conversations, and the conversation being opened |

- A skeleton appears only after 150 milliseconds, so a fast load doesn't flicker.
- The refresh every 2 seconds never shows one: what is on the page stays there.
- On a claim, the policy and the timeline each have their own skeleton until their data arrives. The policy's is as tall as the policy with one line in each row, so the timeline doesn't move. The trip's dates get a row of their own, because beside the Copilot the place and the dates took two lines.
- If the policy can't be loaded, its panel says so. Today it is left out with no word.

### 4. Motion and screen readers

- With reduced motion on, spinners and skeletons stand still. The label still changes, so nothing depends on movement.
- A busy button has `aria-busy`. Skeleton blocks are hidden from screen readers, which hear "Loading the claims" instead.
- `docs/BRAND.md` says that a spinner belongs on a button that waits, and a skeleton on a page that loads.

## Modules

| Module | Change |
|---|---|
| `BusyButton.tsx` (new) | The button, its spinner and its label while busy |
| `useAction.ts` (new) | Sending a request: busy until the page has its new data, a second click ignored, and the reason when it fails |
| `useNewest.ts` (new) | Drops a read that a later one overtook, so an old label can't come back |
| `useDetail.ts`, `ShowDetail.tsx` (new) | A table row's Show button, and reading and scrolling to what it opens |
| `Skeleton.tsx` (new) | The gray lines, rows and panels, and the 150 millisecond wait |
| `ConfirmDialog.tsx`, `StartDialog.tsx`, `useStart.ts` | Open until the answer arrives |
| `SignOff.tsx`, `StopResume.tsx`, `ImprovementPage.tsx`, `RoundPanel.tsx`, `SettingsPage.tsx`, `SignInPage.tsx`, `UserMenu.tsx` | Use the button |
| `VersionsPage.tsx`, `RecipeVersions.tsx` | The button, and scrolling to the panel |
| `copilot/MessageBox.tsx`, `ConfirmationCard.tsx`, `useConversation.ts` | The button, and which answer was clicked |
| `ClaimPage.tsx`, `Timeline.tsx`, `ClaimDetails.tsx` | Know "still loading" from "nothing there" |
| `App.tsx`, the pages, `copilot/Sidebar.tsx`, `EarlierConversations.tsx` | Their skeletons |
| `PageState.tsx` | Only says why a page can't show, once skeletons replace its loading line |
| `styles.css` | The spinner and the skeleton, in colors from the existing tokens |

## Phases

One commit at the end of each phase. Nothing is pushed or deployed.

### Phase 1: buttons and dialogs

- [x] Every button in decision 1 shows its spinner and label while it waits
- [x] A second click on a busy button sends nothing, shown by a test on Sign off and one on Start dispatch
- [x] After a failure the button works again, and the reason shows. In a dialog, what was typed is still there
- [x] Stop and Resume never show their old label between the answer and the page's new data
- [x] Every dialog stays open until its request succeeds, and Cancel and Escape do nothing meanwhile
- [x] Show changes and Show recipe scroll to what they open
- [x] A browser test holds back the answer to a sign-off and to a start, and finds the busy button both times
- [x] With reduced motion on, nothing spins and the label still changes
- [x] `docs/BRAND.md` has the line on spinners and skeletons
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 2: skeletons

- [x] Every page in decision 3 shows its skeleton on a slow first load, and none on a refresh
- [x] A load faster than 150 milliseconds shows no skeleton
- [x] "The agent has not worked on this claim yet" shows only once the steps have loaded and there are none
- [x] A browser test holds back the policy and finds the timeline in the same place before and after it arrives
- [x] A policy that can't be loaded says so
- [x] The skeletons are checked in light and dark, at 1440 by 900 and at 390 pixels wide, and no page scrolls sideways
- [x] `docs/CODE_STANDARDS.md` (the module list) and `docs/STATUS.md` are up to date
- [x] `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Not included

- **Faster requests.** This plan makes waiting clear, not shorter. If the app still feels slow, measuring the requests comes next.
- **Remembering a page's data between visits.** Going back to Claims loads it again, behind a skeleton.
- **Showing a result before the backend confirms it.** Money is involved, so the page says "Signed off" only when it is true.
