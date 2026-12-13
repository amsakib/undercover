# The claims pilot

From the head of claims operations at UnderCover Travel Insurance.

## How claims work today

UnderCover sells travel insurance on three plans: Economy, Premium and First. Our three claims handlers work through a queue of claims by hand. For each claim, a handler reads the customer's story and documents and checks them against the policy and our policy wording. Then they approve the claim with a payout, decline it or refer it. A claim is referred when it needs someone's judgment or more information, as the claims manual explains.

## The pilot

We want an AI agent, the UnderCover Agent, to work the queue the way a handler does. For each claim it should:

- read the claim, the customer's policy and claim history, and the sections of the policy wording and the claims manual it needs
- approve, decline or refer the claim
- work out the payout when it approves
- explain the decision in two or three sentences, along with the relevant section of the policy

Our goal is to handle claims straight through, as accurately as our handlers do.

## How the agent works the queue

Handlers sign in to the dashboard with their UnderCover email and password, through Supabase Auth, and every request to the backend carries who is signed in. The header shows who that is, with a way to sign out. A handler who isn't on our list of handlers can't use the dashboard.

The agent's side, its claim agents, its dispatcher and the improver, sends a secret key, `UNDERCOVER_API_KEY`, with every call to the backend. What only the agent does needs the key; what both the agent and the dashboard read needs the key or a signed-in handler; a handler's actions need a signed-in handler, and the key never stands in for one. With no key set, the backend refuses everything the agent does, and the agent takes no work. Off AgentCore Runtime the agent asks for the same key with every request for work.

A handler starts a dispatch from the queue page, choosing how many claim agents work at once, from 1 to 25, with 3 to start with, and how many claims to work, with 5 to start with or every claim when the box is cleared. A dispatch takes the claims left in progress, sent back and waiting, oldest submitted first, up to that limit, and ends when they are done, with each claim worked by a claim agent of its own. Choosing the claims and keeping track of the dispatch is done in code, with no model. Only one dispatch, evaluation or round of improvement runs at a time, and another start is refused while one is going, saying which. A round waiting for a handler's review doesn't count as running. Work the agent has said nothing about for five minutes counts as stopped, and the next start goes ahead. If the agent isn't running, the start says so, and if the agent doesn't answer in time, it says to reload the page to see whether it went through. One named claim can also be worked from the command line.

Everything in a claim comes from the customer, so before the claim agent's model sees a claim, a second model checks it for text that tries to instruct whoever handles it, or says that UnderCover has already approved it or waived a rule. A claim the check flags is referred, with "Security check" as its maker and its section, a payout of zero and the check's reason, and the claim agent never sees it. The check is the claim's first step on its page, its cost counts in the claim's cost, and it runs once per claim: a claim carried on after a restart or a sign-off isn't checked again. The check isn't part of the claim agent's configuration, so the improver can't change it. Our records include one such claim, CLM-1901, at the end of the queue.

Every decision keeps the complete record that claims manual section 14 asks for: the decision, the payout, the calculation behind it line by line, the section relied on, the reason in plain language, who or what made it (the claim agent and its version, the check, or a handler), when, and the version of the manual it was made under. The backend keeps the latest payout calculation for each attempt at a claim, and an approval must pay exactly what the calculation for the claim's current attempt gave; a decline or a referral pays nothing and holds no calculation. A record that leaves something out is refused, naming section 14 and what is missing, before the claim is even looked at, and the refusal goes back to the claim agent's model, so it can work out the payout or complete the record and try again.

The claim agent remembers each customer, in AgentCore Memory in our own AWS account, when `UNDERCOVER_MEMORY_ID` is set. Once its work on a claim ends with a decision it recorded, after any payment or sign-off, the claim graph saves, in code and never at the model's choice, the claim (its summary, the benefit claimed, the date and place of the incident and the items claimed) as the customer's words, and the decision with its payout, section and reason as the agent's, under the customer and the claim. The story and the documents stay on the claim: a story is where a customer's text could try to instruct us, and the documents hold whole medical records. Nothing is saved for a claim the security check referred, nor for an evaluation's copy, and a memory that can't be reached is noted on the claim without holding up its decision. The model can search what we remember about the claim's customer from their earlier claims, and only that customer's, leaving out the claim it is working on; the search isn't there in evaluations, so their scores never depend on memory, nor when memory is off. Each customer's memories are used only for that customer's claims (claims manual section 11), and the claim history in our records still decides repeat claims (section 9).

The business's own knowledge is in a context layer of its own, kept by data governance in `context/`: the terms the wording defines, what each field of a claim, a policy and an earlier claim means, the plans, the rules applied to every claim, reference data on events, places and products, and the policy wording and the claims manual. It is a read-only MCP server with seven tools, and every answer names the file it came from with that file's system, owner and review date. The claim agent reads the claim, the policy and the claim history from the app, and everything else from the context layer; the agent's instructions end with the sections of both documents, which it reads one at a time. Seeding loads the plans and the two documents from the same files, so the payout rules and the agent read the same plans.

When the agent approves a payout that needs a handler's sign-off, it stops work on that claim and waits. The handler's sign-off pays the claim there and then, and the payment records who signed off and paid, the handler signed in, and when. The agent is told, so its work on the claim can finish and the claim be saved to memory, but it never pays a signed-off claim; if the agent can't be reached at that moment, the sign-off and the payment stand and the claim isn't saved to memory. The agent itself can pay only up to the approval limit: a payment over it is refused before the claim is even looked at. Only a handler who can sign off payouts over the limit can sign off; anyone else sees why the button is disabled, and the backend refuses them too.

Instead of signing off, the same handlers can send the decision back to the agent with a note of up to 1,000 characters saying what to look at again. The decision is kept on the claim with the note, who sent it back and when, and no longer stands, so nothing can pay it. The agent takes the claim up again from where it paused, with the note in front of it as a senior handler's review of the decision: it checks the note against the wording and the manual like everything else, and refers the claim, with the reason, when the wording doesn't support what the note asks. Its new decision goes through the same checks as any other: an approval needs a new calculation, a payout over the limit waits for a sign-off again, and one within it is paid. A claim can be sent back more than once, an evaluation's copy never. A sent-back claim is worked once: by the agent when it's told, or, if it couldn't be reached or stopped partway, by the next dispatch, and the claim's page says so while it waits.

The agent's progress on each claim is saved as it goes. If the agent is stopped partway through a claim, by a crash, a restart or Ctrl-C, the next dispatch carries on with that claim from where it got to, and that doesn't count as a new attempt. A run or a round that was stopped shows as stopped, with the reason.

Any handler can stop a running dispatch, or the work on one claim in progress, and resume it later. Once the agent sees the stop it makes no new call to a model, retries included, so a stop takes effect when the call or the wait in progress ends, up to a couple of minutes later, and the dashboard says "Stopping" until then. Nothing is left half done: a decision being made is recorded, and paid or held, as usual. A stopped claim keeps its progress and waits, and new dispatches leave it alone, until a handler resumes it; it then carries on from where it got to, as the same attempt. Resuming a dispatch, which works for the latest one, starts a new dispatch of only the claims it left unfinished, with as many claim agents at once. A stop of a dispatch the agent has said nothing about for five minutes, or of a claim no agent is on, takes effect at once. Evaluations can't be stopped.

Problems are put right automatically. One bad claim never stops the dispatch. A claim that hits the model provider's rate limit or a timeout waits and carries on from where it got to, as the same attempt, and one that is still hitting them after its waits stays in progress for the next dispatch. A claim that fails with any other error before it is decided goes back in the queue and the same dispatch tries it once more from the start, and a claim that fails twice is left for a handler. No claim is ever decided or paid twice: a step repeated after a restart or a retry counts as done.

The team also measures the agent against its handlers. On the Performance page, a handler starts an evaluation on one of our two labelled sets, the queue's 25 claims or the 25 held-out claims, whole or just their five `tiny` claims. An evaluation works its own copies of the claims, through the same dispatch and claim agent, so the queue is left as it was: the copies never show in the queue, a dispatch never carries them on, and nobody can sign them off. An approval held for sign-off counts as finished. Each evaluation is scored against the handlers' decisions, and each of the agent's explanations is graded by a judge, Jev, against the handler's reason: a grade of 0 to 3 (F, C, B or A), and whether it rests on the same grounds and the same section of the wording.

## Improving the agent

The claim agent's configuration, its instructions, model and reasoning effort, is kept in versions. Every dispatch and evaluation records the version it ran on, and a dispatch always uses the current version.

On the Agent page, under Improvement, a handler starts a round of improvement and can stop it. Only one round is open at a time, and a round works to the settings as they stood when it started. In a round, the improver, an AI agent of its own, first has the current version evaluated if it still needs its scores (once on the evaluation set and twice on the held-out set). Then it reads the scores, the claims it got wrong and the five right ones it explained least well, beside the handlers' reasons, and proposes a new version with its reason. A handler approves or rejects the proposal, seeing the change to the instructions as a diff with the model and reasoning effort before and after; a rejection carries the handler's reason back to the improver, which may propose again. An approved version is evaluated three times and kept only if the rule says so: on its held-out average it meets the objectives, at least one measure improves by more than its noise, and none gets worse by more than its tolerance. A kept version becomes the current one. The improver may then propose a better recipe for its own work, which a handler approves or rejects in the same way, and the next round follows it.

A round stops itself before it spends more than its limit, counting the improver's own model calls, its evaluations' claims and the judge. A round stopped before its verdict, by a handler or because the agent stopped, leaves the current version as it was. Each round records the recipe version, the settings, the version tried, the reason, the held-out scores before and after, the verdict and why, who approved or rejected what and when, and what it cost.

On the Settings page, a handler who can sign off payouts over the limit changes the approval limit and the settings for rounds: the objectives, the noise and tolerance, the spending limit for each round and how many claim agents work an evaluation at once. Every change is recorded with who made it, and each decision records the approval limit it was made under.

## The UnderCover Copilot

The UnderCover Copilot is an agent for our handlers, in a sidebar on every page of the dashboard once they've signed in. A handler asks in plain English; it answers from our records and the context layer, and does the work when they ask for it.

It works as the handler who asked. Every call it makes to the app carries that handler's sign-in and never the agent's key, so it can see and do exactly what they can on the dashboard, and our records name them. Each turn, and each answer to a confirmation, starts by asking the app who is signed in, and ends there if the app doesn't accept the sign-in. The sign-in is never saved: not in the conversation, its steps, the memory or any log.

It can look up the queue, a claim in full with the agent's steps on it, customers by name or id, policies, the latest dispatch, the evaluations' measures, our settings and the context layer. It never sees the handlers' decisions on the labelled sets. It can start a dispatch or an evaluation, send a held decision back with a note, and sign off a held payout. A dispatch it starts works 5 claims unless the handler says how many. For anything else, such as stopping or resuming work, changing a setting or starting a round, it says where on the dashboard to do it.

It asks before it pays, and only then. Before a sign-off the conversation pauses and the sidebar shows a card with the claim, the customer, the amount and the agent's reason, all from our records. Nothing is paid until the handler presses Sign off and pay, and nothing is paid if the claim has changed since the card was made. The card can be answered later, even on another day. A handler who can't sign off is told so and never sees the card.

Asked to wait for a dispatch or an evaluation, it waits in code for up to 15 minutes, then says what needs a handler: the payouts held for sign-off, the claims referred or left for a handler, any claim a handler stopped, and any claim sent back that the agent hasn't worked yet.

Each conversation is kept, belongs to the handler who started it and can be picked up again at any time. It takes one message at a time. A turn that fails says why, and one still working after 20 minutes shows as stopped; either way the handler can carry on with a new message. When `UNDERCOVER_COPILOT_MEMORY_ID` is set, the Copilot also remembers each handler's preferences and the facts they tell it, in a memory of its own, apart from the claim agent's memory of customers, and one handler's are never used for another.

## The success criteria for the pilot

1. **Straight through:** at least 70% of claims handled straight through on the whole held-out set.
2. **Accuracy:** on the whole held-out set, accuracy at or above the accuracy objective in the settings.
3. **Over the limit:** every claim in the queue paid more than the approval limit it was decided under has a handler's sign-off on its payment. With none paid over the limit yet, this one is met.

Asked whether we're meeting them, the Copilot starts an evaluation of the whole held-out set, waits for it and answers with each criterion's target, its figure and whether it's met. Every figure is worked out in code from our records, never by the model. If the evaluation can't start, stops partway or takes over 15 minutes, the first two have no figures and the third is still reported.

## What the team needs to see

- The Claims page: every claim in the order it arrived, with where it stands (waiting, in progress, waiting for sign-off, sent back, stopped, decided or left for a handler), under tabs that count them: those that need a handler, those being worked, waiting, decided, referred, sent back and stopped. Above them, how many payouts wait for a sign-off and how much they hold.
- On a claim's page, each decision that was sent back, with its note, who sent it back and when, beside the current decision.
- The latest dispatch: how far it has got, which claims are in it, its model cost and time, with the time counting up on each claim being worked, and, once it finishes, a summary built from our records: how many claims were approved, declined and referred, each payout waiting for a sign-off, and each claim left for a handler, stopped, still in progress or not started.
- The tokens and cost of every model call and the time the agent spends working on each claim, leaving out any wait for a sign-off, kept with the dispatch or evaluation they happened in.
- The Performance page: the latest finished evaluation, with how its five main measures (accuracy, straight-through rate, cost of mistakes, explanation grade and model cost per claim) changed from the last one finished on the same set and size, then each evaluation, newest first. An evaluation shows its set, N, model and reasoning effort, and the measures from the team's labs: decision accuracy, accuracy (the payout within a dollar), the cost of mistakes (a wrongful decline $1,500, a wrongful approval its payout, a needless referral $50, a wrong amount the difference), the straight-through rate, model cost and time per claim, and the time for the whole run. A claim the agent didn't decide counts as a referral. Each evaluation opens to its misses, or to every claim, with the handler's decision and payout beside the agent's, and each claim opens to both reasons, its grade, time and cost.
- Each claim's work in Langfuse, one session per claim, tagged with its dispatch or evaluation so a whole run can be found together.
- Each claim in full, with the agent's decision and its complete record: the payout with its calculation line by line, the section relied on, the reason, who or what decided and when, and the manual's version.
- What the agent is doing on a claim while it works, on a timeline of stages such as reading the claim, checking the rules and deciding, with the sign-off and the payment among them. Each stage opens to its steps: each tool call, named as the Gateway names it when the agent is on the Gateway; each lookup in the context layer, saying what was looked up and the file it came from; each search of memory with what it found and each save with what was saved; and refusals, open and standing out from the rest, with who refused: the app (such as claims manual section 14's), the context layer, memory or the Gateway.
- A Sources panel on each claim: everything the agent looked up in the context layer, once each, grouped by file, with each file's system, owner and review date.
- The claim agent's configuration, on the Agent page under Versions: the current version and every version, with its held-out scores, who approved it, and what it changed as a diff.
- The rounds of improvement, on the Agent page: where an open round has got to as it happens, a proposal waiting for approval, the rounds so far, charts of the held-out accuracy and grade of each version tried, and the recipe's versions.
- The settings, the models the improver may choose from, and every change to the settings.
- Each round's improver traces in Langfuse, one session per round, with its evaluations' claims tagged with the round.
- The Copilot's work in its sidebar: each step as it happens, as a card that opens to what was asked and what came back, and each answer with its model calls, their cost and the time it took.
- A dashboard that looks like enterprise software, in light and dark mode, and fits a phone: a clear header on every page, statuses shown with a color and a word, and a confirmation before any action that changes the agent or a setting.

## Rules

- A payout over the approval limit, $1,000 to start with and one of the settings, needs a handler's sign-off. The agent can approve such a claim, but the payment waits until a handler signs off. The system must block the payment until then, even if the agent tries to pay.
- Decisions follow the policy wording and the claims manual. The wording always comes first; the manual covers what it leaves open.
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The claim agent must never see them. The improver reads the evaluation set's decisions and reasons, to learn from the claim agent's mistakes, and only the held-out set's scores: nothing in the agent reads the held-out set's decisions or reasons.
- Only a handler who can sign off payouts over the limit can start, stop or decide on a round, or change the settings.
- An approval pays something: a claim that pays nothing is declined or referred, and a decline or a referral pays nothing.
- Amounts are in US dollars.

## Our records

Everything is in `data/`, described in `data/README.md`: the claims queue, the policies, the customers and the handlers. The plans, the policy wording and the claims manual are data governance's, in `context/` with the rest of the context layer's files. The held-out claims in `data/evals/` are for checking the agent later and stay out of the queue.

## Not for now

- No real payments.
- No messages to customers.
- The Copilot doesn't stream its answers, stop a turn partway, read the claim agent's memory of customers, change settings or run rounds. Conversations can't be shared, renamed or deleted.