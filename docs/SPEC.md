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

A handler starts a dispatch from the queue page, choosing how many claim agents work at once, from 1 to 25, with 3 to start with. A dispatch works every claim left in progress and every waiting claim, oldest submitted first, with each claim worked by a claim agent of its own. Choosing the claims and keeping track of the dispatch is done in code, with no model. Only one dispatch or evaluation runs at a time, and a second start is refused while one is going. If the agent's service isn't running, the start says so. One named claim can also be worked from the command line.

When the agent approves a payout that needs a handler's sign-off, it stops work on that claim and waits, keeping everything it has worked out. As soon as a handler signs off, the agent picks the claim up from where it stopped and pays it; between the sign-off and the payment the claim shows as in progress. If the agent isn't running at that moment, it picks the claim up the next time it runs. The payment records who signed off and when. For now a handler can only sign off; rejecting a held payout comes later.

The agent's progress on each claim is saved as it goes. If the agent is stopped partway through a claim, by a crash, a restart or Ctrl-C, the next dispatch carries on with that claim from where it got to, and that doesn't count as a new attempt. A dispatch that was stopped shows as stopped.

Problems are put right automatically. One bad claim never stops the dispatch. A claim that hits the model provider's rate limit or a timeout waits and carries on from where it got to, as the same attempt, and one that is still hitting them after its waits stays in progress for the next dispatch. A claim that fails with any other error before it is decided goes back in the queue and the same dispatch tries it once more from the start, and a claim that fails twice is left for a handler. No claim is ever decided or paid twice: a step repeated after a restart or a retry counts as done.

The team also measures the agent against its handlers. On the Scoreboard page, a handler starts an evaluation on one of our two labelled sets, the queue's 25 claims or the 25 held-out claims, whole or just their five `tiny` claims. An evaluation works its own copies of the claims, through the same dispatch and claim agent, so the queue is left as it was: the copies never show in the queue, a dispatch never carries them on, and nobody can sign them off. An approval held for sign-off counts as finished. Each evaluation is scored against the handlers' decisions.

## What the team needs to see

- The queue, with where each claim stands: waiting, in progress, waiting for sign-off, decided or left for a handler.
- The latest dispatch: each of its claims and where it stands, its model cost and time, and, once it finishes, a summary built from our records: how many claims were approved, declined and referred, each payout waiting for a sign-off, and each claim left for a handler or still in progress.
- The tokens and cost of every model call and the time the agent spends working on each claim, leaving out any wait for a sign-off, kept with the dispatch or evaluation they happened in.
- The scoreboard: each evaluation, newest first, with its set, N, model and reasoning effort, and the measures from the team's labs: decision accuracy, accuracy (the payout within a dollar), the cost of mistakes (a wrongful decline $1,500, a wrongful approval its payout, a needless referral $50, a wrong amount the difference), the straight-through rate, model cost and time per claim, and the time for the whole run. A claim the agent didn't decide counts as a referral. Each evaluation opens to its claims, with the handler's decision and payout beside the agent's and the misses easy to spot.
- Each claim's work in Langfuse, one session per claim, tagged with its dispatch or evaluation so a whole run can be found together.
- Each claim in full, with the agent's decision and its reasons.
- What the agent is doing on a claim while it works, step by step, and the sections of the wording and the manual it read.
- The claim agent's instructions, read only.

## Rules

- A payout over $1,000 needs a handler's sign-off. The agent can approve such a claim, but the payment waits until a handler signs off. The system must block the payment until then, even if the agent tries to pay.
- Decisions follow the policy wording and the claims manual. The wording always comes first; the manual covers what it leaves open.
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The agent must never see them.
- Amounts are in US dollars.

## Our records

Everything is in `data/`, described in `data/README.md`: the claims queue, the policies, the customers, the plans, the handlers, the policy wording and the claims manual. The held-out claims in `data/evals/` are for checking the agent later and stay out of the queue.

## Not for now

- No sign-in. Everyone who uses the screens sees everything.
- No real payments.
- No messages to customers.