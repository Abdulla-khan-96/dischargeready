import { useEffect, useState, type FormEvent } from "react";
import { fetchDemoAccounts } from "../api/client";
import type { DemoAccount } from "../types/tracker";

interface LoginViewProps {
  busy: boolean;
  error: string | null;
  onLogin: (email: string, password: string) => Promise<void>;
}

export function LoginView({ busy, error, onLogin }: LoginViewProps) {
  const [email, setEmail] = useState("riya.kapoor@synthetic-hospital.local");
  const [password, setPassword] = useState("");
  const [demoAccounts, setDemoAccounts] = useState<DemoAccount[]>([]);

  useEffect(() => {
    void fetchDemoAccounts()
      .then(setDemoAccounts)
      .catch(() => {
        // Demo accounts endpoint disabled outside local dev.
      });
  }, []);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    await onLogin(email.trim(), password);
  }

  return (
    <div className="login-page">
      <div className="synthetic-banner">
        SYNTHETIC DATA ONLY — DEMO ENVIRONMENT · Not affiliated with any hospital or insurer.
      </div>
      <div className="login-card">
        <h1>DischargeReady</h1>
        <p className="muted">
          Sign in to access cashless pre-authorisation &amp; discharge preparation (Milestones 1–6).
        </p>
        {error && (
          <div className="error-banner" role="alert" style={{ margin: "12px 0" }}>
            <span>{error}</span>
          </div>
        )}
        <form className="stack-form" onSubmit={(e) => void handleSubmit(e)}>
          <label>
            <span>Email</span>
            <input
              type="text"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label>
            <span>Password</span>
            <input
              type="password"
              required
              placeholder="Local dev synthetic password: DemoPass!2026"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <button type="submit" className="btn-primary" disabled={busy}>
            {busy ? "Signing in..." : "Sign In"}
          </button>
        </form>

        {demoAccounts.length > 0 && (
          <div className="demo-accounts">
            <div className="subtext" style={{ marginBottom: 6 }}>
              Synthetic demo accounts (click to fill email; password is{" "}
              <code>DemoPass!2026</code>):
            </div>
            <div className="demo-chip-list">
              {demoAccounts.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  className="btn-secondary btn-compact"
                  onClick={() => setEmail(acc.email)}
                >
                  {acc.name} · {acc.role} ({acc.hospital_code})
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
