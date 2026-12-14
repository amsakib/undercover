import type { Turn } from "../api";
import { duration } from "../format";
import { ModelCost } from "../ModelFigures";
import { Answer } from "./Answer";
import { ConfirmationCard } from "./ConfirmationCard";
import { StepCard } from "./StepCard";

const CARRY_ON = "You can carry on with a new message.";

function Asked({ message }: Readonly<{ message: string }>) {
  return <p className="copilot-asked">{message}</p>;
}

function Working() {
  return (
    <p className="copilot-working" role="status">
      <span className="dots" aria-hidden="true">
        <span />
        <span />
        <span />
      </span>
      Working
    </p>
  );
}

function Spent({ turn }: Readonly<{ turn: Turn }>) {
  const calls = turn.model_calls === 1 ? "model call" : "model calls";
  return (
    <p className="copilot-spent">
      {turn.model_calls} {calls} · <ModelCost amount={turn.cost} /> ·{" "}
      {duration(turn.seconds)}
    </p>
  );
}

function Ending({ turn }: Readonly<{ turn: Turn }>) {
  if (turn.status === "done")
    return (
      <>
        <Answer text={turn.answer ?? ""} />
        <Spent turn={turn} />
      </>
    );
  const title = turn.status === "failed" ? "This didn't work" : "Stopped";
  return (
    <div className="copilot-problem">
      <p>
        <strong>{title}.</strong> {turn.reason}
      </p>
      <p>{CARRY_ON}</p>
    </div>
  );
}

function OneTurn({
  turn,
  answering,
  onAnswer,
}: Readonly<{
  turn: Turn;
  answering: boolean | null;
  onAnswer: (stepId: number, confirmed: boolean) => void;
}>) {
  const card = turn.confirmation;
  const betweenSteps = turn.steps.at(-1)?.status !== "working";
  return (
    <section className="copilot-turn" aria-label={turn.message}>
      <Asked message={turn.message} />
      {turn.steps.length > 0 && (
        <ol className="copilot-cards">
          {turn.steps.map((step) => (
            <StepCard key={step.step_id} step={step} />
          ))}
        </ol>
      )}
      {turn.status === "waiting" && card && (
        <ConfirmationCard
          confirmation={card}
          answering={answering}
          onAnswer={(confirmed) => {
            onAnswer(card.step_id, confirmed);
          }}
        />
      )}
      {turn.status === "working" && betweenSteps && <Working />}
      {turn.status !== "working" && turn.status !== "waiting" && (
        <Ending turn={turn} />
      )}
    </section>
  );
}

export function Conversation({
  turns,
  sending,
  answering,
  onAnswer,
}: Readonly<{
  turns: Turn[];
  sending: string | null;
  answering: boolean | null;
  onAnswer: (stepId: number, confirmed: boolean) => void;
}>) {
  return (
    <>
      {turns.map((turn) => (
        <OneTurn
          key={turn.turn_id}
          turn={turn}
          answering={answering}
          onAnswer={onAnswer}
        />
      ))}
      {sending !== null && (
        <section className="copilot-turn" aria-label={sending}>
          <Asked message={sending} />
          <Working />
        </section>
      )}
    </>
  );
}
