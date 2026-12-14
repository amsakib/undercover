import { useState, type SyntheticEvent } from "react";
import { signIn } from "./auth";
import { BusyButton } from "./BusyButton";
import { Icon, type IconName } from "./icons";
import "./signin.css";
import { useAction } from "./useAction";

const PROMISES: [IconName, string][] = [
  ["agent", "Decides routine claims"],
  ["waiting", "Waits for a person's sign-off"],
  ["approve", "Improves with approval"],
];

/** What UnderCover is, for someone who sees it for the first time. */
function Pitch() {
  return (
    <section className="signin-pitch" aria-label="About UnderCover">
      <p className="brand">
        UnderCover <span className="tagline">Claims</span>
      </p>
      <div>
        <h2>
          AI agents decide travel claims. People stay in charge of the money.
        </h2>
        <ul>
          {PROMISES.map(([icon, promise]) => (
            <li key={promise}>
              <Icon name={icon} size={20} />
              {promise}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

export function SignInPage({ notice }: Readonly<{ notice: string }>) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, failed, send } = useAction();
  const before = busy ? "" : notice;
  const error = failed
    ? "That email and password didn't match. Check them and try again, or ask your team lead to reset your password."
    : before;

  const submit = (event: SyntheticEvent) => {
    event.preventDefault();
    send("sign_in", () => signIn(email, password));
  };

  return (
    <main className="signin">
      <Pitch />
      <form className="signin-form" onSubmit={submit}>
        <h1>Sign in</h1>
        <p className="muted">
          Sign in with your UnderCover email and password.
        </p>
        <label>
          Email
          <input
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
            }}
          />
        </label>
        <label>
          Password
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => {
              setPassword(e.target.value);
            }}
          />
        </label>
        <BusyButton
          type="submit"
          className="primary"
          busy={busy !== null}
          working="Signing in"
        >
          Sign in
        </BusyButton>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
    </main>
  );
}
