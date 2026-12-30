import { useState } from "react";
import { signIn } from "../api";
import type { SignedInUser } from "../types";

// The sign-in screen (docs/security_plan.md). Accounts are made by an admin with `python -m app.users create`;
// there is no sign-up here on purpose.
export function SignIn({ onSignedIn, notice }: { onSignedIn: (user: SignedInUser) => void; notice?: string }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  return (
    <main className="app signin-page">
      <form
        className="card signin-card"
        onSubmit={(e) => {
          e.preventDefault();
          setBusy(true);
          setError(null);
          signIn(email, password)
            .then((result) => onSignedIn(result.user))
            .catch((err: Error) => {
              setError(err.message);
              setPassword("");
            })
            .finally(() => setBusy(false));
        }}
      >
        <h1>Litigation Portfolio Collateral Monitor</h1>
        <p className="muted">Sign in to continue. Accounts are created by the administrator.</p>
        {notice && <p className="muted">{notice}</p>}
        <label className="decision-field">
          <span>Email</span>
          <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="decision-field">
          <span>Password</span>
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="cmp-submit" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
