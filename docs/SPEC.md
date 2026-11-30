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

One run of the agent works the whole queue. It chooses the order, plans its work as a to-do list and keeps it up to date, hands each claim to a fresh helper that works that one claim, and finishes with a short summary for the handlers. A run can be capped at a number of claims, leaving the rest waiting, and the agent can also be run on one named claim.

When the agent approves a payout that needs a handler's sign-off, it stops work on that claim and waits, keeping everything it has worked out. As soon as a handler signs off, the agent picks the claim up from where it stopped and pays it; between the sign-off and the payment the claim shows as in progress. If the agent isn't running at that moment, it picks the claim up the next time it runs. The payment records who signed off and when. For now a handler can only sign off; rejecting a held payout comes later.

The agent's progress on each claim is saved as it goes. If the agent is stopped partway through a claim, by a crash, a restart or Ctrl-C, it carries on with that claim from where it got to the next time it runs, and that doesn't count as a new attempt. A queue run that was stopped is closed by the next run, with where each of its claims ended up.

Problems are put right automatically. One bad claim never stops the run. A claim that fails with an error before it is decided goes back in the queue to be tried again from the start, and a claim that fails twice is left for a handler. No claim is ever decided or paid twice: a step repeated after a restart counts as done. Before it finishes, the agent checks that it has not missed a waiting claim within its cap. If the model provider's rate limit outlasts the retries, the run stops cleanly and the claim goes back in the queue without counting as a failure.

## What the team needs to see

- The queue, with where each claim stands: waiting, in progress, waiting for sign-off, decided or left for a handler.
- The to-do list of the current run, as the agent fills it in and ticks it off, and the run's summary.
- Each claim in full, with the agent's decision and its reasons.
- What the agent is doing on a claim while it works, step by step, and the sections of the wording and the manual it read.
- The agent's instructions for running the queue and for working a claim, read only.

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