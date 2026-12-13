import { useState, type SyntheticEvent } from "react";
import { signIn } from "./auth";
import "./signin.css";

export function SignInPage({ notice }: Readonly<{ notice: string }>) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(notice);
  const [busy, setBusy] = useState(false);

  const submit = (event: SyntheticEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    signIn(email, password)
      .catch(() => {
        setError(
          "That email and password didn't match. Check them and try again, or ask your team lead to reset your password.",
        );
      })
      .finally(() => {
        setBusy(false);
      });
  };

  return (
    <main className="signin">
      <form className="panel signin-form" onSubmit={submit}>
        <p className="brand">
          UnderCover <span className="tagline">Claims</span>
        </p>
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
        <button type="submit" className="primary" disabled={busy}>
          {busy ? "Signing in" : "Sign in"}
        </button>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
    </main>
  );
}
