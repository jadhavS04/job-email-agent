import { useCallback, useEffect, useState } from "react";
import { api, getStoredToken, setStoredToken } from "./api";

const STATUS_FILTERS = [
  { key: "ALL", label: "All" },
  { key: "READY_FOR_REVIEW", label: "Ready to Review" },
  { key: "NEEDS_REVIEW", label: "Needs Attention" },
  { key: "SENT", label: "Sent" },
  { key: "FAILED", label: "Failed" },
  { key: "DELIVERY_UNCERTAIN", label: "Uncertain" },
  { key: "SKIPPED", label: "Skipped" },
];

function loadRazorpayScript() {
  return new Promise((resolve) => {
    if (window.Razorpay) {
      resolve(true);
      return;
    }
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.onload = () => resolve(true);
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

export default function App() {
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [tab, setTab] = useState("workspace");
  const [health, setHealth] = useState(null);
  const [usage, setUsage] = useState(null);
  const [modelInfo, setModelInfo] = useState(null);
  const [gmail, setGmail] = useState(null);
  const [plans, setPlans] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [resumes, setResumes] = useState([]);
  const [profile, setProfile] = useState("");
  const [analytics, setAnalytics] = useState(null);
  const [billingHistory, setBillingHistory] = useState({ payments: [], subscriptions: [] });
  const [toast, setToast] = useState(null);

  const notify = useCallback((text, kind = "info") => {
    setToast({ text, kind, id: Date.now() });
  }, []);

  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(null), 6000);
    return () => clearTimeout(t);
  }, [toast]);

  const loadSession = useCallback(async () => {
    try {
      const [h, p] = await Promise.all([api.health(), api.plans()]);
      setHealth(h);
      setPlans(p);
    } catch {
      /* backend offline */
    }
    try {
      const me = await api.me();
      setUser(me.user);
      setUsage(me.usage);
    } catch {
      setUser(null);
      setStoredToken("");
    } finally {
      setAuthChecked(true);
    }
  }, []);

  const refreshWorkspace = useCallback(async () => {
    if (!user) return;
    try {
      const [u, m, g, j, r, prof, pl] = await Promise.all([
        api.usage(),
        api.model(),
        api.gmailStatus(),
        api.listJobs(),
        api.listResumes(),
        api.getProfile(),
        api.plans(),
      ]);
      setUsage(u);
      setModelInfo(m);
      setGmail(g);
      setJobs(j.items || []);
      setResumes(r.items || []);
      setProfile(prof.profile || "");
      setPlans(pl);
    } catch (err) {
      if (err.status === 401) {
        setUser(null);
        setStoredToken("");
      }
    }
  }, [user]);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  useEffect(() => {
    if (!user) return undefined;
    refreshWorkspace();
    const timer = setInterval(() => {
      if (!document.hidden) refreshWorkspace();
    }, 5000);
    return () => clearInterval(timer);
  }, [user, refreshWorkspace]);

  useEffect(() => {
    if (!user) return;
    if (tab === "analytics") api.analytics().then(setAnalytics).catch(() => {});
    if (tab === "billing") api.billingHistory().then(setBillingHistory).catch(() => {});
  }, [user, tab]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("gmail") === "connected") {
      notify("Gmail account connected successfully.", "success");
      window.history.replaceState({}, "", "/");
    }
  }, [notify]);

  const handleLogout = async () => {
    try {
      await api.logout();
    } catch {
      /* ignore */
    }
    setStoredToken("");
    setUser(null);
    notify("Signed out.");
  };

  if (!authChecked) {
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
        <p className="muted">Loading Job Email Agent...</p>
      </div>
    );
  }

  if (!user) {
    return (
      <>
        <AuthScreen
          health={health}
          onSuccess={(res) => {
            setStoredToken(res.access_token);
            setUser(res.user);
            notify(`Welcome, ${res.user.name}!`, "success");
          }}
          notify={notify}
        />
        {toast && <Toast toast={toast} onClose={() => setToast(null)} />}
      </>
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">JE</div>
          <div>
            <div>Job Email Agent</div>
            <div style={{ fontSize: 11, color: "#94a3b8", fontWeight: 500 }}>Multi-User SaaS</div>
          </div>
        </div>

        <nav className="nav-list" aria-label="Primary navigation">
          {[
            ["workspace", "Dashboard & Inbox"],
            ["tracker", `Applications (${jobs.length})`],
            ["resumes", `Resumes & Profile (${resumes.length})`],
            ["analytics", "Analytics"],
            ["billing", "Plans & Billing"],
          ].map(([key, label]) => (
            <button
              key={key}
              className={`nav-item ${tab === key ? "active" : ""}`}
              onClick={() => setTab(key)}
            >
              <span>{label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-foot">
          <div>
            <strong>{user.name}</strong>
            <div style={{ color: "#94a3b8", wordBreak: "break-all" }}>{user.email}</div>
          </div>
          <div>
            Plan: <strong>{usage?.plan_name || "Free Starter"}</strong>
          </div>
          <button className="btn sm" onClick={handleLogout}>
            Sign out
          </button>
          <div style={{ display: "flex", gap: 10, fontSize: 12 }}>
            <a href="/privacy" target="_blank" rel="noreferrer" style={{ color: "#94a3b8" }}>
              Privacy
            </a>
            <a href="/terms" target="_blank" rel="noreferrer" style={{ color: "#94a3b8" }}>
              Terms
            </a>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-badges">
            <span className={`pill ${health?.dry_run ? "warn" : "ok"}`}>
              {health?.dry_run ? "Safety: DRY_RUN=true (No live recruiter sends)" : "Live Gmail Mode (Explicit approval required)"}
            </span>
            {modelInfo && (
              <span className="pill info">
                {modelInfo.provider} · {modelInfo.model}
              </span>
            )}
            <span className={`pill ${gmail?.connected ? "ok" : "warn"}`}>
              {gmail?.connected ? `Gmail connected (${gmail.google_email || "gmail.send"})` : "Gmail not connected"}
            </span>
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            {gmail?.connected ? (
              <button
                className="btn sm"
                onClick={async () => {
                  await api.gmailDisconnect();
                  await refreshWorkspace();
                  notify("Gmail disconnected.");
                }}
              >
                Disconnect Gmail
              </button>
            ) : (
              <button
                className="btn primary sm"
                onClick={async () => {
                  try {
                    const data = await api.gmailConnectUrl();
                    window.location.href = data.authorization_url;
                  } catch (err) {
                    notify(err.message, "error");
                  }
                }}
              >
                Connect Gmail
              </button>
            )}
          </div>
        </header>

        <main className="content">
          {tab === "workspace" && (
            <WorkspaceView
              jobs={jobs}
              usage={usage}
              resumes={resumes}
              profile={profile}
              onUploaded={async (msg) => {
                notify(msg, "success");
                await refreshWorkspace();
              }}
              onOpenTracker={() => setTab("tracker")}
              onOpenResumes={() => setTab("resumes")}
              notify={notify}
            />
          )}

          {tab === "tracker" && (
            <TrackerView
              jobs={jobs}
              resumes={resumes}
              usage={usage}
              health={health}
              gmail={gmail}
              onRefresh={refreshWorkspace}
              notify={notify}
            />
          )}

          {tab === "resumes" && (
            <ResumesProfileView
              resumes={resumes}
              usage={usage}
              profile={profile}
              onRefresh={refreshWorkspace}
              notify={notify}
            />
          )}

          {tab === "analytics" && <AnalyticsView analytics={analytics} usage={usage} />}

          {tab === "billing" && (
            <BillingView
              plans={plans}
              usage={usage}
              history={billingHistory}
              onRefresh={async () => {
                await refreshWorkspace();
                const bh = await api.billingHistory();
                setBillingHistory(bh);
              }}
              notify={notify}
            />
          )}
        </main>
      </div>

      {toast && <Toast toast={toast} onClose={() => setToast(null)} />}
    </div>
  );
}

function AuthScreen({ health, onSuccess, notify }) {
  const [mode, setMode] = useState("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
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
          notify("Development reset token generated and pre-filled below.", "success");
        } else {
          notify(res.message);
        }
        setMode("reset_confirm");
      } else if (mode === "reset_confirm") {
        await api.confirmPasswordReset(resetToken, newPassword);
        notify("Password updated. Sign in with your new password.", "success");
        setMode("login");
      }
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-shell">
      <section className="auth-hero">
        <span className="pill info" style={{ width: "fit-content" }}>
          AI Job Application Assistant · {health?.dry_run === false ? "Approval Required" : "Safe Mode (DRY_RUN)"}
        </span>
        <h1>Turn job screenshots into tailored applications in seconds.</h1>
        <p>
          Upload job-post screenshots from LinkedIn, WhatsApp, X, or Naukri. Gemini extracts the role, matches it
          against your PDF resume, and drafts a personalized email that only sends after your explicit approval.
        </p>
        <ul className="hero-points">
          <li>✓ Per-user encrypted Gmail OAuth (`gmail.send` only)</li>
          <li>✓ Resume match scoring + missing-skill analysis</li>
          <li>✓ Mandatory human review, Test Send, and duplicate protection</li>
        </ul>
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <div className="auth-tabs">
            <button type="button" className={mode === "login" ? "active" : ""} onClick={() => setMode("login")}>
              Sign in
            </button>
            <button type="button" className={mode === "register" ? "active" : ""} onClick={() => setMode("register")}>
              Create account
            </button>
            <button
              type="button"
              className={mode.startsWith("reset") ? "active" : ""}
              onClick={() => setMode("reset_request")}
            >
              Reset
            </button>
          </div>

          <form onSubmit={submit}>
            {mode === "register" && (
              <div className="field">
                <label>Full Name</label>
                <input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} />
              </div>
            )}

            {mode !== "reset_confirm" && (
              <div className="field">
                <label>Email</label>
                <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
            )}

            {(mode === "login" || mode === "register") && (
              <div className="field">
                <label>Password</label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={mode === "register" ? 8 : 1}
                />
              </div>
            )}

            {mode === "reset_confirm" && (
              <>
                <div className="field">
                  <label>Reset Token</label>
                  <input value={resetToken} onChange={(e) => setResetToken(e.target.value)} required />
                </div>
                <div className="field">
                  <label>New Password (min 8 chars)</label>
                  <input
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    required
                    minLength={8}
                  />
                </div>
              </>
            )}

            <button className="btn primary" style={{ width: "100%" }} disabled={busy}>
              {busy
                ? "Please wait..."
                : mode === "register"
                ? "Create Free Account"
                : mode === "login"
                ? "Sign in"
                : mode === "reset_request"
                ? "Request Password Reset"
                : "Confirm New Password"}
            </button>
          </form>
          <p className="muted" style={{ marginTop: 14, textAlign: "center" }}>
            <a href="/privacy" target="_blank" rel="noreferrer">Privacy Policy</a> ·{" "}
            <a href="/terms" target="_blank" rel="noreferrer">Terms of Service</a>
          </p>
        </div>
      </section>
    </div>
  );
}

function WorkspaceView({ jobs, usage, resumes, profile, onUploaded, onOpenTracker, onOpenResumes, notify }) {
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [resumeId, setResumeId] = useState("");
  const [tone, setTone] = useState("formal");
  const [drag, setDrag] = useState(false);
  const [uploading, setUploading] = useState(false);

  const ready = jobs.filter((j) => j.status === "READY_FOR_REVIEW").length;
  const sent = jobs.filter((j) => j.status === "SENT").length;
  const attention = jobs.filter((j) => ["NEEDS_REVIEW", "FAILED", "DELIVERY_UNCERTAIN", "RETRY_REQUIRED"].includes(j.status)).length;
  const scored = jobs.filter((j) => typeof j.match_score === "number");
  const avgScore = scored.length ? Math.round(scored.reduce((a, b) => a + b.match_score, 0) / scored.length) : "—";

  const activeResume = resumes.find((r) => r.is_active) || resumes[0];
  const effectiveResumeId = resumeId || activeResume?.id || "";

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!selectedFiles.length) return;
    setUploading(true);
    try {
      const res = await api.uploadScreenshots(selectedFiles, effectiveResumeId || null, tone);
      setSelectedFiles([]);
      await onUploaded(`Queued ${res.uploaded} screenshot(s); skipped ${res.skipped.length}.`);
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setUploading(false);
    }
  };

  const dailyPct = usage?.daily_limit ? Math.min(100, Math.round((usage.daily_used / usage.daily_limit) * 100)) : 0;
  const monthlyPct = usage?.monthly_limit ? Math.min(100, Math.round((usage.monthly_used / usage.monthly_limit) * 100)) : 0;
  const dailyAiPct = usage?.daily_ai_limit ? Math.min(100, Math.round((usage.daily_ai_used / usage.daily_ai_limit) * 100)) : 0;
  const monthlyAiPct = usage?.monthly_ai_limit ? Math.min(100, Math.round((usage.monthly_ai_used / usage.monthly_ai_limit) * 100)) : 0;

  return (
    <>
      {!profile.trim() && resumes.length === 0 && (
        <div className="banner warn">
          Upload a PDF resume or fill in your Candidate Profile before analyzing job screenshots.{" "}
          <button className="btn sm" onClick={onOpenResumes} style={{ marginLeft: 8 }}>
            Go to Resumes & Profile
          </button>
        </div>
      )}

      <section className="kpi-grid">
        <div className="kpi">
          <span className="kpi-value">{jobs.length}</span>
          <span className="muted">Total Applications</span>
        </div>
        <div className="kpi">
          <span className="kpi-value">{ready}</span>
          <span className="muted">Ready for Review</span>
        </div>
        <div className="kpi">
          <span className="kpi-value">{sent}</span>
          <span className="muted">Sent via Gmail</span>
        </div>
        <div className="kpi">
          <span className="kpi-value">{attention}</span>
          <span className="muted">Needs Attention</span>
        </div>
        <div className="kpi">
          <span className="kpi-value">{avgScore === "—" ? "—" : `${avgScore}%`}</span>
          <span className="muted">Avg Resume Match</span>
        </div>
      </section>

      <div className="grid-2">
        <section className="card">
          <h2>Upload Job Screenshots</h2>
          <p className="muted">PNG, JPG, or WEBP up to 12 MB each. Extracted details are never auto-sent.</p>
          <form onSubmit={handleUpload}>
            <label
              className={`dropzone ${drag ? "over" : ""}`}
              style={{ display: "block", marginBottom: 12 }}
              onDragOver={(e) => {
                e.preventDefault();
                setDrag(true);
              }}
              onDragLeave={() => setDrag(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDrag(false);
                setSelectedFiles([...e.dataTransfer.files]);
              }}
            >
              <input
                type="file"
                multiple
                accept="image/png,image/jpeg,image/webp"
                style={{ display: "none" }}
                onChange={(e) => setSelectedFiles([...e.target.files])}
              />
              <strong>
                {selectedFiles.length
                  ? `${selectedFiles.length} screenshot(s) selected`
                  : "Drop job screenshots here or click to browse"}
              </strong>
              <div className="muted" style={{ marginTop: 4 }}>
                {selectedFiles.map((f) => f.name).join(", ") || "Supports LinkedIn, WhatsApp, X, Naukri captures"}
              </div>
            </label>

            <div className="grid-2">
              <div className="field">
                <label>Resume Profile</label>
                <select value={effectiveResumeId} onChange={(e) => setResumeId(e.target.value)}>
                  <option value="">Profile text only</option>
                  {resumes.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.filename} {r.is_active ? "(Default)" : ""}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Email Tone</label>
                <select value={tone} onChange={(e) => setTone(e.target.value)}>
                  {(usage?.allowed_tones || ["formal"]).map((t) => (
                    <option key={t} value={t}>
                      {t.charAt(0).toUpperCase() + t.slice(1)}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <button className="btn primary" disabled={uploading || selectedFiles.length === 0}>
              {uploading ? "Uploading & Queuing..." : "Analyze Screenshots"}
            </button>
          </form>
        </section>

        <section className="card">
          <h2>Plan & Usage Quotas</h2>
          <p className="muted">
            Active plan: <strong>{usage?.plan_name || "Free Starter"}</strong> ({usage?.billing_label || "Free"})
          </p>
          <div style={{ marginBottom: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
              <span>Daily email quota</span>
              <strong>
                {usage?.daily_used ?? 0} / {usage?.daily_limit ?? 5}
              </strong>
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${dailyPct}%` }} />
            </div>
          </div>

          <div style={{ marginBottom: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
              <span>Monthly / Pass quota</span>
              <strong>
                {usage?.monthly_used ?? 0} / {usage?.monthly_limit ?? 150}
              </strong>
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${monthlyPct}%` }} />
            </div>
          </div>

          <div style={{ marginBottom: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
              <span>Daily AI extraction credits</span>
              <strong>
                {usage?.daily_ai_used ?? 0} / {usage?.daily_ai_limit ?? 5}
              </strong>
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${dailyAiPct}%` }} />
            </div>
          </div>

          <div style={{ marginBottom: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
              <span>Period AI extraction credits</span>
              <strong>
                {usage?.monthly_ai_used ?? 0} / {usage?.monthly_ai_limit ?? 50}
              </strong>
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${monthlyAiPct}%` }} />
            </div>
          </div>

          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
            <span>Resume slots</span>
            <strong>
              {usage?.resumes_used ?? 0} / {usage?.resume_limit ?? "Unlimited"}
            </strong>
          </div>
        </section>
      </div>

      <section className="card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
          <h2 style={{ margin: 0 }}>Recent Applications</h2>
          <button className="btn sm" onClick={onOpenTracker}>
            Open Full Tracker
          </button>
        </div>
        {jobs.length === 0 ? (
          <p className="muted">No applications yet. Upload a screenshot above to get started.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Role</th>
                <th>Company</th>
                <th>Recruiter</th>
                <th>Match</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {jobs.slice(0, 6).map((j) => (
                <tr key={j.id}>
                  <td>{j.role || j.filename}</td>
                  <td>{j.company || "—"}</td>
                  <td>{j.recruiter_email || "Missing"}</td>
                  <td>{typeof j.match_score === "number" ? `${j.match_score}%` : "—"}</td>
                  <td>
                    <span className={`pill ${j.status}`}>{j.status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}

function TrackerView({ jobs, resumes, usage, health, gmail, onRefresh, notify }) {
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [openId, setOpenId] = useState(null);
  const [selectedJobDetail, setSelectedJobDetail] = useState(null);
  const [sendModalJob, setSendModalJob] = useState(null);
  const [resumePreviewUrl, setResumePreviewUrl] = useState("");

  const filtered = jobs.filter((j) => {
    if (statusFilter !== "ALL" && j.status !== statusFilter) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      const hay = `${j.company} ${j.role} ${j.recruiter_email} ${j.filename}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const toggleOpen = async (jobId) => {
    if (openId === jobId) {
      setOpenId(null);
      setSelectedJobDetail(null);
      return;
    }
    setOpenId(jobId);
    try {
      const full = await api.getJob(jobId);
      setSelectedJobDetail(full);
    } catch (err) {
      notify(err.message, "error");
    }
  };

  const handleExportCsv = async () => {
    try {
      const blob = await api.exportCsv();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "job_applications.csv";
      a.click();
      URL.revokeObjectURL(url);
      notify("CSV exported.", "success");
    } catch (err) {
      notify(err.message, "error");
    }
  };

  return (
    <>
      <div className="card">
        <div className="filter-bar">
          <div className="filter-pills">
            {STATUS_FILTERS.map((f) => (
              <button
                key={f.key}
                className={`filter-pill ${statusFilter === f.key ? "active" : ""}`}
                onClick={() => setStatusFilter(f.key)}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <input
              placeholder="Search company, role, email..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ padding: "7px 10px", borderRadius: 8, border: "1px solid #cbd5e1", minWidth: 220 }}
            />
            <button
              className="btn sm"
              onClick={handleExportCsv}
              title={usage?.csv_export ? "Export CSV" : "Pro plan required"}
            >
              Export CSV {!usage?.csv_export && "(Pro)"}
            </button>
          </div>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="card">
          <p className="muted">No applications match your current filters.</p>
        </div>
      ) : (
        <div className="job-list">
          {filtered.map((j) => {
            const detail = openId === j.id && selectedJobDetail ? selectedJobDetail : j;
            return (
              <article key={j.id} className="job-card">
                <div className="job-head">
                  <div className="job-summary">
                    <img className="thumb" src={j.image_url} alt="Screenshot thumbnail" />
                    <div>
                      <strong>{j.role || j.filename}</strong>
                      <div className="muted">
                        {j.company || "Company unknown"} · {j.recruiter_email || "No verified recruiter email"} ·{" "}
                        {j.location || "Location unspecified"}
                      </div>
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span className="pill">Match: {typeof j.match_score === "number" ? `${j.match_score}/100` : "—"}</span>
                    <span className={`pill ${j.status}`}>{j.status}</span>
                    <button className="btn sm" onClick={() => toggleOpen(j.id)}>
                      {openId === j.id ? "Close" : "Review & Edit"}
                    </button>
                  </div>
                </div>

                {openId === j.id && (
                  <JobReviewEditor
                    key={`${detail.id}-${detail.updated_at}`}
                    job={detail}
                    resumes={resumes}
                    usage={usage}
                    gmail={gmail}
                    onPreviewResume={(url) => setResumePreviewUrl(url)}
                    onOpenSendModal={(updatedJob) => setSendModalJob(updatedJob)}
                    onRefresh={async () => {
                      await onRefresh();
                      const fresh = await api.getJob(j.id);
                      setSelectedJobDetail(fresh);
                    }}
                    notify={notify}
                  />
                )}
              </article>
            );
          })}
        </div>
      )}

      {sendModalJob && (
        <SendApprovalModal
          job={sendModalJob}
          health={health}
          onClose={() => setSendModalJob(null)}
          onSent={async () => {
            setSendModalJob(null);
            await onRefresh();
            if (openId === sendModalJob.id) {
              setSelectedJobDetail(await api.getJob(sendModalJob.id));
            }
          }}
          notify={notify}
        />
      )}

      {resumePreviewUrl && (
        <div className="modal-backdrop" onClick={() => setResumePreviewUrl("")}>
          <div className="modal" style={{ maxWidth: 860 }} onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h3 style={{ margin: 0 }}>Resume Attachment Preview</h3>
              <button className="btn sm" onClick={() => setResumePreviewUrl("")}>
                Close
              </button>
            </div>
            <iframe
              src={resumePreviewUrl}
              title="Resume Preview"
              style={{ width: "100%", height: "70vh", border: "1px solid #cbd5e1", borderRadius: 8 }}
            />
          </div>
        </div>
      )}
    </>
  );
}

function JobReviewEditor({ job, resumes, usage, gmail, onPreviewResume, onOpenSendModal, onRefresh, notify }) {
  const locked = job.status === "SENT" || job.status === "SENDING";
  const [company, setCompany] = useState(job.company || "");
  const [role, setRole] = useState(job.role || "");
  const [location, setLocation] = useState(job.location || "");
  const [recruiterName, setRecruiterName] = useState(job.recruiter_name || "");
  const [recruiterEmail, setRecruiterEmail] = useState(job.recruiter_email || "");
  const [description, setDescription] = useState(job.description || "");
  const [resumeId, setResumeId] = useState(job.resume_id || resumes.find((r) => r.is_active)?.id || "");
  const [tone, setTone] = useState(job.email_tone || "formal");
  const [subject, setSubject] = useState(job.subject || "");
  const [body, setBody] = useState(job.body || "");
  const [busy, setBusy] = useState(false);

  const runAction = async (fn, successMsg) => {
    setBusy(true);
    try {
      const res = await fn();
      if (successMsg) notify(successMsg, "success");
      await onRefresh();
      return res;
    } catch (err) {
      notify(err.message, "error");
      return null;
    } finally {
      setBusy(false);
    }
  };

  const selectedResume = resumes.find((r) => r.id === resumeId);

  return (
    <div className="review-grid">
      <div>
        <h3 style={{ marginTop: 0 }}>Original Screenshot & Match Analysis</h3>
        <a href={job.image_url} target="_blank" rel="noreferrer">
          <img className="screenshot-frame" src={job.image_url} alt="Uploaded job post" />
        </a>

        <div style={{ marginTop: 12 }}>
          <div className="muted">
            <strong>Matching Skills:</strong>
          </div>
          <div className="chips">
            {(job.matching_skills || []).length ? (
              job.matching_skills.map((s) => (
                <span key={s} className="chip match">
                  ✓ {s}
                </span>
              ))
            ) : (
              <span className="muted">None detected yet</span>
            )}
          </div>

          <div className="muted" style={{ marginTop: 8 }}>
            <strong>Missing / Gap Skills:</strong>
          </div>
          <div className="chips">
            {(job.missing_skills || []).length ? (
              job.missing_skills.map((s) => (
                <span key={s} className="chip miss">
                  {s}
                </span>
              ))
            ) : (
              <span className="muted">No missing skills flagged</span>
            )}
          </div>
        </div>

        {(job.deliveries || []).length > 0 && (
          <div style={{ marginTop: 14 }}>
            <strong>Delivery History</strong>
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Status</th>
                  <th>Recipient</th>
                  <th>Gmail ID</th>
                </tr>
              </thead>
              <tbody>
                {job.deliveries.map((d) => (
                  <tr key={d.id}>
                    <td>{d.attempt_number}</td>
                    <td>{d.is_test ? "TEST_SENT" : d.delivery_status}</td>
                    <td>{d.recipient_email}</td>
                    <td>{d.gmail_message_id || d.error_message || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div>
        {job.error && <div className="banner warn" style={{ marginBottom: 12 }}>{job.error}</div>}

        {job.status === "DELIVERY_UNCERTAIN" && (
          <div className="banner error" style={{ marginBottom: 12 }}>
            Delivery is uncertain. Check your Gmail Sent folder first, then confirm:
            <div className="actions-row">
              <button
                className="btn sm success"
                disabled={busy}
                onClick={() => runAction(() => api.resolveUncertain(job.id, "sent"), "Marked as Sent.")}
              >
                I see it in Gmail Sent
              </button>
              <button
                className="btn sm"
                disabled={busy}
                onClick={() => runAction(() => api.resolveUncertain(job.id, "retry"), "Unlocked for retry.")}
              >
                Not in Sent — Allow Retry
              </button>
            </div>
          </div>
        )}

        <div className="grid-2">
          <div className="field">
            <label>Company</label>
            <input value={company} onChange={(e) => setCompany(e.target.value)} disabled={locked} />
          </div>
          <div className="field">
            <label>Role</label>
            <input value={role} onChange={(e) => setRole(e.target.value)} disabled={locked} />
          </div>
        </div>

        <div className="grid-2">
          <div className="field">
            <label>Location</label>
            <input value={location} onChange={(e) => setLocation(e.target.value)} disabled={locked} />
          </div>
          <div className="field">
            <label>Recruiter Name</label>
            <input value={recruiterName} onChange={(e) => setRecruiterName(e.target.value)} disabled={locked} />
          </div>
        </div>

        <div className="field">
          <label>Recruiter Email (Required for sending)</label>
          <input
            value={recruiterEmail}
            onChange={(e) => setRecruiterEmail(e.target.value)}
            disabled={locked}
            placeholder="recruiter@company.com"
          />
        </div>

        <div className="field">
          <label>Extracted Job Description</label>
          <textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} disabled={locked} />
        </div>

        <div className="grid-2">
          <div className="field">
            <label>
              Resume Attachment{" "}
              {selectedResume && (
                <button
                  type="button"
                  className="btn sm"
                  style={{ marginLeft: 6, padding: "2px 8px" }}
                  onClick={() => onPreviewResume(selectedResume.preview_url)}
                >
                  Preview PDF
                </button>
              )}
            </label>
            <select value={resumeId} onChange={(e) => setResumeId(e.target.value)} disabled={locked}>
              <option value="">No attachment</option>
              {resumes.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.filename}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label>Email Tone</label>
            <select value={tone} onChange={(e) => setTone(e.target.value)} disabled={locked}>
              {(usage?.allowed_tones || ["formal"]).map((t) => (
                <option key={t} value={t}>
                  {t.charAt(0).toUpperCase() + t.slice(1)}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="field">
          <label>Email Subject</label>
          <input value={subject} onChange={(e) => setSubject(e.target.value)} disabled={locked} />
        </div>

        <div className="field">
          <label>Email Body</label>
          <textarea rows={8} value={body} onChange={(e) => setBody(e.target.value)} disabled={locked} />
        </div>

        {!locked && (
          <div className="actions-row">
            <button
              className="btn"
              disabled={busy}
              onClick={() =>
                runAction(
                  () =>
                    api.updateDetails(job.id, {
                      company,
                      role,
                      location,
                      recruiter_name: recruiterName,
                      recruiter_email: recruiterEmail,
                      description,
                      resume_id: resumeId || null,
                      email_tone: tone,
                    }),
                  "Job details saved & match score updated."
                )
              }
            >
              Save Details
            </button>

            <button
              className="btn"
              disabled={busy}
              onClick={() => runAction(() => api.redraft(job.id, { resume_id: resumeId || null, tone }), "AI email regenerated.")}
            >
              Regenerate Email
            </button>

            <button
              className="btn primary"
              disabled={busy}
              onClick={() =>
                runAction(
                  () =>
                    api.updateDraft(job.id, {
                      recruiter_email: recruiterEmail,
                      subject,
                      body,
                      resume_id: resumeId || null,
                      company,
                      role,
                      location,
                    }),
                  "Draft saved and marked Ready for Review."
                )
              }
            >
              Save Draft
            </button>

            <button
              className="btn"
              disabled={busy || !gmail?.connected}
              title={!gmail?.connected ? "Connect Gmail first" : "Sends ONLY to TEST_EMAIL_ADDRESS with no attachment"}
              onClick={() => runAction(() => api.testSend(job.id), "Test email sent to TEST_EMAIL_ADDRESS (recruiter NOT emailed).")}
            >
              Test Send
            </button>

            <button
              className="btn success"
              disabled={busy || !gmail?.connected}
              onClick={async () => {
                const res = await runAction(() =>
                  api.updateDraft(job.id, {
                    recruiter_email: recruiterEmail,
                    subject,
                    body,
                    resume_id: resumeId || null,
                    company,
                    role,
                    location,
                  })
                );
                if (res?.job) onOpenSendModal(res.job);
              }}
            >
              Review & Approve Send
            </button>

            {["FAILED", "NEEDS_REVIEW", "SKIPPED", "RETRY_REQUIRED"].includes(job.status) && (
              <button
                className="btn"
                disabled={busy}
                onClick={() => runAction(() => api.retry(job.id), "Re-queued for Gemini processing.")}
              >
                Retry Processing
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function SendApprovalModal({ job, health, onClose, onSent, notify }) {
  const [confirmed, setConfirmed] = useState(false);
  const [confirmDup, setConfirmDup] = useState(false);
  const [dupWarning, setDupWarning] = useState("");
  const [sending, setSending] = useState(false);

  const handleSend = async () => {
    setSending(true);
    try {
      const res = await api.send(job.id, confirmDup);
      notify(`Email sent via Gmail (ID: ${res.gmail_message_id || "ok"}).`, "success");
      await onSent();
    } catch (err) {
      if (err.status === 409 && err.message.includes("last 30 days")) {
        setDupWarning(err.message);
      } else {
        notify(err.message, "error");
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2 style={{ marginTop: 0 }}>Confirm & Approve Outgoing Email</h2>
        {health?.dry_run && (
          <div className="banner warn" style={{ marginBottom: 12 }}>
            <strong>DRY_RUN=true is active.</strong> Live recruiter sending is disabled by safety policy. Use{" "}
            <strong>Test Send</strong> to verify delivery to your test inbox.
          </div>
        )}
        {dupWarning && (
          <div className="banner error" style={{ marginBottom: 12 }}>
            {dupWarning}
            <label style={{ display: "flex", gap: 8, marginTop: 8 }}>
              <input type="checkbox" checked={confirmDup} onChange={(e) => setConfirmDup(e.target.checked)} />
              <span>Yes, send anyway despite 30-day duplicate alert</span>
            </label>
          </div>
        )}

        <div className="card" style={{ background: "#f8fafc", marginBottom: 14 }}>
          <div><strong>To:</strong> {job.recruiter_email}</div>
          <div><strong>Company / Role:</strong> {job.company || "—"} — {job.role || "—"}</div>
          <div><strong>Attachment:</strong> {job.resume_filename || "None"}</div>
          <div><strong>Subject:</strong> {job.subject}</div>
          <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit", margin: "10px 0 0" }}>{job.body}</pre>
        </div>

        <label style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 16 }}>
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          <span>I reviewed the recipient, subject, message, and resume attachment and explicitly approve sending.</span>
        </label>

        <div className="actions-row" style={{ justifyContent: "flex-end" }}>
          <button className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn success" disabled={!confirmed || sending} onClick={handleSend}>
            {sending ? "Sending..." : "Approve & Send Now"}
          </button>
        </div>
      </div>
    </div>
  );
}

function ResumesProfileView({ resumes, usage, profile, onRefresh, notify }) {
  const [text, setText] = useState(profile);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setText(profile);
  }, [profile]);

  const handleResumeUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      await api.uploadResume(file);
      notify("PDF resume uploaded and parsed.", "success");
      await onRefresh();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  };

  return (
    <div className="grid-2">
      <section className="card">
        <h2>PDF Resumes ({resumes.length} / {usage?.resume_limit ?? "Unlimited"})</h2>
        <p className="muted">Upload PDF resumes. Text is extracted automatically for skill matching and email drafting.</p>
        <input type="file" accept="application/pdf,.pdf" onChange={handleResumeUpload} disabled={busy} />

        <div style={{ display: "grid", gap: 10, marginTop: 14 }}>
          {resumes.map((r) => (
            <div key={r.id} className="card" style={{ padding: 14, background: "#f8fafc" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>
                  {r.filename} {r.is_active && <span className="pill ok">Default</span>}
                </strong>
                <div style={{ display: "flex", gap: 6 }}>
                  <a className="btn sm" href={r.preview_url} target="_blank" rel="noreferrer">
                    Preview
                  </a>
                  {!r.is_active && (
                    <button
                      className="btn sm"
                      onClick={async () => {
                        await api.activateResume(r.id);
                        await onRefresh();
                      }}
                    >
                      Set Default
                    </button>
                  )}
                  <button
                    className="btn sm danger"
                    onClick={async () => {
                      await api.deleteResume(r.id);
                      notify("Resume deleted.");
                      await onRefresh();
                    }}
                  >
                    Delete
                  </button>
                </div>
              </div>
              {r.preview_text && (
                <p className="muted" style={{ margin: "8px 0 0", whiteSpace: "pre-wrap" }}>
                  {r.preview_text.slice(0, 220)}...
                </p>
              )}
            </div>
          ))}
        </div>
      </section>

      <section className="card">
        <h2>Candidate Profile</h2>
        <p className="muted">AI uses only facts present in your profile and uploaded resume. Never fabricates experience.</p>
        <div className="field">
          <textarea rows={14} value={text} onChange={(e) => setText(e.target.value)} />
        </div>
        <button
          className="btn primary"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await api.saveProfile(text);
              notify("Profile saved.", "success");
              await onRefresh();
            } catch (err) {
              notify(err.message, "error");
            } finally {
              setBusy(false);
            }
          }}
        >
          Save Candidate Profile
        </button>
      </section>
    </div>
  );
}

function AnalyticsView({ analytics, usage }) {
  if (!analytics) return <div className="card muted">Loading analytics...</div>;
  const statuses = Object.entries(analytics.status_breakdown || {});
  return (
    <div className="grid-2">
      <section className="card">
        <h2>Application Outcomes</h2>
        <p className="muted">
          Total processed: <strong>{analytics.total_jobs}</strong> · Avg match score:{" "}
          <strong>{analytics.average_match_score ?? "—"}%</strong>
        </p>
        {statuses.length === 0 ? (
          <p className="muted">No application data yet.</p>
        ) : (
          statuses.map(([st, count]) => {
            const pct = analytics.total_jobs ? Math.round((count / analytics.total_jobs) * 100) : 0;
            return (
              <div key={st} style={{ marginBottom: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                  <span>{st}</span>
                  <strong>{count}</strong>
                </div>
                <div className="progress-track">
                  <div className="progress-fill" style={{ width: `${pct}%` }} />
                </div>
              </div>
            );
          })
        )}
      </section>

      <section className="card">
        <h2>Top Companies & AI Usage</h2>
        <p className="muted">
          Month AI tokens: <strong>{usage?.ai_tokens_month ?? 0}</strong> · Est. AI cost:{" "}
          <strong>${usage?.ai_cost_usd ?? 0}</strong>
        </p>
        <table>
          <thead>
            <tr>
              <th>Company</th>
              <th>Applications</th>
            </tr>
          </thead>
          <tbody>
            {(analytics.top_companies || []).map((c) => (
              <tr key={c.name}>
                <td>{c.name}</td>
                <td>{c.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function BillingView({ plans, usage, history, onRefresh, notify }) {
  const [busyPlan, setBusyPlan] = useState("");
  const catalog = plans?.plans ? Object.values(plans.plans) : [];
  const activePlan = usage?.plan || "free";

  const startCheckout = async (planId) => {
    setBusyPlan(planId);
    try {
      const orderData = await api.createOrder(planId);
      const loaded = await loadRazorpayScript();
      if (!loaded || !window.Razorpay) {
        notify(`Order ${orderData.order.id} created, but Razorpay Checkout JS could not load.`, "error");
        return;
      }
      const rzp = new window.Razorpay({
        key: orderData.key_id,
        amount: orderData.order.amount,
        currency: orderData.order.currency,
        name: "Job Email Agent",
        description: `Upgrade to ${planId} plan`,
        order_id: orderData.order.id,
        handler: async (response) => {
          try {
            const verified = await api.verifyPayment(response);
            notify(`Payment verified! Active plan: ${verified.plan}.`, "success");
            await onRefresh();
          } catch (err) {
            notify(err.message, "error");
          }
        },
      });
      rzp.open();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setBusyPlan("");
    }
  };

  return (
    <>
      <div className="card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <div>
            <h2 style={{ margin: 0 }}>Subscription Plans</h2>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              Current plan: <strong>{usage?.plan_name}</strong>
              {usage?.subscription?.expires_at && ` · Valid until ${new Date(usage.subscription.expires_at).toLocaleDateString()}`}
            </p>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              className="btn sm"
              onClick={async () => {
                try {
                  const res = await api.reconcileBilling();
                  notify(
                    res.reconciled
                      ? `Reconciled ${res.reconciled} payment(s); active plan: ${res.activated_plan}.`
                      : "No pending captured orders found.",
                    res.reconciled ? "success" : "info"
                  );
                  await onRefresh();
                } catch (err) {
                  notify(err.message, "error");
                }
              }}
            >
              Sync Pending Payments
            </button>
            {activePlan !== "free" && (
              <button
                className="btn danger sm"
                onClick={async () => {
                  await api.cancelSubscription();
                  notify("Subscription cancelled.");
                  await onRefresh();
                }}
              >
                Cancel Subscription
              </button>
            )}
          </div>
        </div>
      </div>

      <div className="pricing-grid">
        {catalog.map((p) => {
          const isCurrent = p.id === activePlan;
          return (
            <div key={p.id} className={`plan-card ${isCurrent ? "current" : ""}`}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>{p.name}</strong>
                {isCurrent && <span className="pill ok">Current</span>}
              </div>
              <div className="plan-price">{p.billing_label}</div>
              <ul className="plan-features">
                <li>✓ {p.daily_ai_limit} AI extractions / day ({p.monthly_ai_limit} / {p.duration_days === 7 ? "pass" : "month"})</li>
                <li>✓ {p.daily} emails / day ({p.monthly} / {p.duration_days === 7 ? "pass" : "month"})</li>
                <li>✓ {p.resume_limit ?? "Unlimited"} PDF resume(s)</li>
                <li>✓ Tones: {p.allowed_tones.join(", ")}</li>
                <li>✓ Model tier: {p.model_tier}</li>
                <li>{p.csv_export ? "✓ CSV export included" : "— No CSV export"}</li>
              </ul>
              {p.id !== "free" && (
                <button
                  className="btn primary"
                  style={{ marginTop: "auto" }}
                  disabled={busyPlan === p.id || isCurrent}
                  onClick={() => startCheckout(p.id)}
                >
                  {isCurrent ? "Active Plan" : busyPlan === p.id ? "Starting Checkout..." : `Upgrade (${p.billing_label})`}
                </button>
              )}
            </div>
          );
        })}
      </div>

      <section className="card">
        <h3>Payment History</h3>
        {history.payments.length === 0 ? (
          <p className="muted">No payment orders recorded yet.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Order ID</th>
                <th>Plan</th>
                <th>Amount</th>
                <th>Status</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {history.payments.map((pay) => (
                <tr key={pay.id}>
                  <td>{pay.id}</td>
                  <td>{pay.plan_id}</td>
                  <td>₹{(pay.amount / 100).toFixed(2)}</td>
                  <td>
                    <span className={`pill ${pay.status === "PAID" ? "ok" : pay.status === "FAILED" ? "danger" : "info"}`}>
                      {pay.status}
                    </span>
                  </td>
                  <td>{new Date(pay.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}

function Toast({ toast, onClose }) {
  return (
    <div className={`toast ${toast.kind}`} role="status">
      <span style={{ flex: 1 }}>{toast.text}</span>
      <button className="btn sm" onClick={onClose}>
        ×
      </button>
    </div>
  );
}
