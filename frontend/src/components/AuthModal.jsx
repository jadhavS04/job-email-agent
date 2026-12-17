import { useState } from "react";
import { api, resolveApiUrl } from "../api";
import BrandLogo from "./BrandLogo";

export default function AuthModal({ initialMode = "login", health, onClose, onSuccess, notify }) {
  const [mode, setMode] = useState(initialMode);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (mode === "register") {
        const res = await api.register({ name, email, password });
        onSuccess(res);
      } else if (mode === "login") {
        const res = await api.login({ email, password });
        onSuccess(res);
      } else if (mode === "reset_request") {
        const res = await api.requestPasswordReset(email);
        if (res.dev_reset_token) {
          setResetToken(res.dev_reset_token);
          notify("Development reset token generated and pre-filled.", "success");
        } else {
          notify(res.message, "info");
        }
        setMode("reset_confirm");
      } else if (mode === "reset_confirm") {
        await api.confirmPasswordReset(resetToken, newPassword);
        notify("Password updated. Sign in with your new password.", "success");
        setMode("login");
      }
    } catch (err) {
      setError(err.message);
      notify(err.message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Account Access" onClick={onClose}>
      <div className="modal auth-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <BrandLogo size={32} />
          <button type="button" className="btn ghost sm" onClick={onClose} aria-label="Close dialog">
            ✕
          </button>
        </div>

        <p className="muted" style={{ marginTop: 10 }}>
          {health?.dry_run === false
            ? "Explicit human approval is enforced before any email is sent."
            : "Development Safe Mode active (DRY_RUN=true). Test Send enabled."}
        </p>

        <div className="seg-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "login"}
            className={mode === "login" ? "active" : ""}
            onClick={() => { setError(""); setMode("login"); }}
          >
            Sign in
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "register"}
            className={mode === "register" ? "active" : ""}
            onClick={() => { setError(""); setMode("register"); }}
          >
            Get Started
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode.startsWith("reset")}
            className={mode.startsWith("reset") ? "active" : ""}
            onClick={() => { setError(""); setMode("reset_request"); }}
          >
            Reset Password
          </button>
        </div>

        {error && <div className="alert danger" style={{ marginBottom: 12 }}>{error}</div>}

        <form onSubmit={submit}>
          {mode === "register" && (
            <div className="field">
              <label htmlFor="auth-name">Full Name</label>
              <input id="auth-name" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} placeholder="Alex Rivera" />
            </div>
          )}

          {mode !== "reset_confirm" && (
            <div className="field">
              <label htmlFor="auth-email">Work or Personal Email</label>
              <input id="auth-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required placeholder="you@example.com" />
            </div>
          )}

          {(mode === "login" || mode === "register") && (
            <div className="field">
              <label htmlFor="auth-password">Password</label>
              <input
                id="auth-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={mode === "register" ? 8 : 1}
                placeholder={mode === "register" ? "At least 8 characters" : "Enter your password"}
              />
            </div>
          )}

          {mode === "reset_confirm" && (
            <>
              <div className="field">
                <label htmlFor="auth-token">Reset Token</label>
                <input id="auth-token" value={resetToken} onChange={(e) => setResetToken(e.target.value)} required />
              </div>
              <div className="field">
                <label htmlFor="auth-newpw">New Password</label>
                <input
                  id="auth-newpw"
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  required
                  minLength={8}
                />
              </div>
            </>
          )}

          <button className="btn primary full" disabled={busy}>
            {busy
              ? "Working..."
              : mode === "register"
              ? "Create Apliora AI Account"
              : mode === "login"
              ? "Sign in to Workspace"
              : mode === "reset_request"
              ? "Generate Reset Token"
              : "Update Password"}
          </button>
        </form>

        <p className="muted" style={{ marginTop: 14, textAlign: "center" }}>
          <a href={resolveApiUrl("/privacy")} target="_blank" rel="noreferrer">Privacy Policy</a> ·{" "}
          <a href={resolveApiUrl("/terms")} target="_blank" rel="noreferrer">Terms of Service</a>
        </p>
      </div>
    </div>
  );
}
