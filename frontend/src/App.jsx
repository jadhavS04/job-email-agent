import { useCallback, useEffect, useState } from "react";
import { api, setStoredToken } from "./api";
import AuthModal from "./components/AuthModal";
import BrandLogo from "./components/BrandLogo";
import {
  BillingView,
  IntegrationsView,
  JobAnalysisView,
  LegalDocumentView,
  OverviewView,
  PipelineView,
  ProfileSettingsView,
  ResumeLibraryView,
} from "./components/DashboardViews";
import LandingPage from "./components/LandingPage";

const NAV_ITEMS = [
  ["overview", "Overview", "◈"],
  ["analyze", "Job Analysis", "✦"],
  ["pipeline", "Email Drafts & Pipeline", "▤"],
  ["resumes", "Resume Library", "❐"],
  ["integrations", "Integrations", "⇄"],
  ["billing", "Subscription & Billing", "◇"],
  ["settings", "Profile & Settings", "⚙"],
];

const PREFS_KEY = "apliora_workspace_prefs";
function loadPrefs() {
  try {
    return { testReminder: true, batchMode: true, ...JSON.parse(localStorage.getItem(PREFS_KEY) || "{}") };
  } catch {
    return { testReminder: true, batchMode: true };
  }
}

export default function App() {
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [authModalMode, setAuthModalMode] = useState("");
  const [tab, setTab] = useState("overview");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [loadingData, setLoadingData] = useState(false);

  const [health, setHealth] = useState(null);
  const [plans, setPlans] = useState(null);
  const [usage, setUsage] = useState(null);
  const [modelInfo, setModelInfo] = useState(null);
  const [gmail, setGmail] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [resumes, setResumes] = useState([]);
  const [profile, setProfile] = useState("");
  const [analytics, setAnalytics] = useState(null);
  const [billingHistory, setBillingHistory] = useState({ payments: [], subscriptions: [] });
  const [prefs, setPrefs] = useState(loadPrefs);
  const [toast, setToast] = useState(null);

  const updatePref = useCallback((key, val) => {
    setPrefs((prev) => {
      const next = { ...prev, [key]: val };
      try {
        localStorage.setItem(PREFS_KEY, JSON.stringify(next));
      } catch {
        /* ignore storage restrictions */
      }
      return next;
    });
  }, []);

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

  const refreshWorkspace = useCallback(async (withSpinner = false) => {
    if (!user) return;
    if (withSpinner) setLoadingData(true);
    try {
      const [u, m, g, j, r, prof, pl, an] = await Promise.all([
        api.usage(),
        api.model(),
        api.gmailStatus(),
        api.listJobs(),
        api.listResumes(),
        api.getProfile(),
        api.plans(),
        api.analytics(),
      ]);
      setUsage(u);
      setModelInfo(m);
      setGmail(g);
      setJobs(j.items || []);
      setResumes(r.items || []);
      setProfile(prof.profile || "");
      setPlans(pl);
      setAnalytics(an);
    } catch (err) {
      if (err.status === 401) {
        setUser(null);
        setStoredToken("");
      }
    } finally {
      if (withSpinner) setLoadingData(false);
    }
  }, [user]);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  useEffect(() => {
    if (!user) return undefined;
    refreshWorkspace(true);
    const timer = setInterval(() => {
      if (!document.hidden) refreshWorkspace(false);
    }, 5000);
    return () => clearInterval(timer);
  }, [user, refreshWorkspace]);

  useEffect(() => {
    if (!user) return;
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

  const cleanPath = (typeof window !== "undefined" ? window.location.pathname : "/").replace(/\/+$/, "") || "/";
  if (["/privacy", "/terms", "/refund"].includes(cleanPath)) {
    return <LegalDocumentView path={cleanPath} />;
  }

  if (!authChecked) {
    return (
      <div className="boot-screen">
        <BrandLogo size={42} />
        <p className="muted" style={{ marginTop: 12 }}>Initializing Apliora AI...</p>
      </div>
    );
  }

  if (!user) {
    return (
      <>
        <LandingPage plans={plans} onOpenAuth={(mode) => setAuthModalMode(mode)} />
        {authModalMode && (
          <AuthModal
            initialMode={authModalMode}
            health={health}
            onClose={() => setAuthModalMode("")}
            onSuccess={(res) => {
              setStoredToken(res.access_token);
              setUser(res.user);
              setAuthModalMode("");
              notify(`Welcome to Apliora AI, ${res.user.name}.`, "success");
            }}
            notify={notify}
          />
        )}
        {toast && <Toast toast={toast} onClose={() => setToast(null)} />}
      </>
    );
  }

  const activeNavTitle = NAV_ITEMS.find(([k]) => k === tab)?.[1] || "Workspace";

  return (
    <div className={`app-shell ${sidebarCollapsed ? "collapsed" : ""}`}>
      <div className="ambient-glow" aria-hidden="true" />

      <aside className={`sidebar ${mobileNavOpen ? "mobile-open" : ""}`} aria-label="Workspace navigation">
        <div className="sidebar-top">
          <BrandLogo compact={sidebarCollapsed} size={34} />
          <button
            type="button"
            className="btn ghost sm desktop-only"
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setSidebarCollapsed((v) => !v)}
          >
            {sidebarCollapsed ? "»" : "«"}
          </button>
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map(([key, label, icon]) => (
            <button
              key={key}
              type="button"
              className={`nav-item ${tab === key ? "active" : ""}`}
              title={label}
              onClick={() => {
                setTab(key);
                setMobileNavOpen(false);
              }}
            >
              <span className="nav-icon" aria-hidden="true">{icon}</span>
              {!sidebarCollapsed && <span className="nav-label">{label}</span>}
              {!sidebarCollapsed && key === "pipeline" && jobs.length > 0 && (
                <span className="nav-badge">{jobs.length}</span>
              )}
            </button>
          ))}
        </nav>

        <div className="sidebar-foot">
          {!sidebarCollapsed && (
            <div className="user-pill">
              <strong>{user.name}</strong>
              <div className="muted" style={{ wordBreak: "break-all" }}>{user.email}</div>
              <div style={{ marginTop: 4 }}>
                Plan: <strong style={{ color: "var(--cyan)" }}>{usage?.plan_name || "Free Starter"}</strong>
              </div>
            </div>
          )}

          <button type="button" className="btn secondary sm full" onClick={handleLogout}>
            {sidebarCollapsed ? "⏻" : "Sign out"}
          </button>

          {!sidebarCollapsed && (
            <div className="legal-mini">
              <a href="/privacy" target="_blank" rel="noreferrer">Privacy</a>
              <a href="/terms" target="_blank" rel="noreferrer">Terms</a>
              <a href="/refund" target="_blank" rel="noreferrer">Refund</a>
            </div>
          )}
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <button
              type="button"
              className="btn ghost sm mobile-toggle"
              aria-label="Toggle workspace menu"
              onClick={() => setMobileNavOpen((v) => !v)}
            >
              ☰
            </button>
            <h1 className="page-title">{activeNavTitle}</h1>
          </div>

          <div className="topbar-badges">
            <span className={`pill ${health?.dry_run ? "warn" : "ok"}`}>
              {health?.dry_run ? "Sandbox Mode" : "Verified Delivery"}
            </span>
            <span className="pill info">{usage?.plan_name || "Free Starter"}</span>
            <span className={`pill ${gmail?.connected ? "ok" : "warn"}`}>
              {gmail?.connected ? `Gmail: ${gmail.google_email || "Connected"}` : "Gmail Disconnected"}
            </span>
            {!gmail?.connected && (
              <button
                type="button"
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
          {tab === "overview" && (
            <OverviewView
              loading={loadingData}
              jobs={jobs}
              usage={usage}
              analytics={analytics}
              resumes={resumes}
              profile={profile}
              onNavigate={setTab}
            />
          )}

          {tab === "analyze" && (
            <JobAnalysisView
              jobs={jobs}
              resumes={resumes}
              usage={usage}
              onUploaded={async (msg) => {
                notify(msg, "success");
                await refreshWorkspace(false);
              }}
              onOpenPipeline={() => setTab("pipeline")}
              notify={notify}
            />
          )}

          {tab === "pipeline" && (
            <PipelineView
              jobs={jobs}
              resumes={resumes}
              usage={usage}
              health={health}
              gmail={gmail}
              prefs={prefs}
              onRefresh={() => refreshWorkspace(false)}
              onOpenBilling={() => setTab("billing")}
              notify={notify}
            />
          )}

          {tab === "resumes" && (
            <ResumeLibraryView
              resumes={resumes}
              usage={usage}
              onRefresh={() => refreshWorkspace(false)}
              notify={notify}
            />
          )}

          {tab === "integrations" && (
            <IntegrationsView
              gmail={gmail}
              modelInfo={modelInfo}
              health={health}
              usage={usage}
              prefs={prefs}
              onUpdatePref={updatePref}
              onOpenBilling={() => setTab("billing")}
              onRefresh={() => refreshWorkspace(false)}
              notify={notify}
            />
          )}

          {tab === "billing" && (
            <BillingView
              plans={plans}
              usage={usage}
              history={billingHistory}
              onRefresh={async () => {
                await refreshWorkspace(false);
                setBillingHistory(await api.billingHistory());
              }}
              notify={notify}
            />
          )}

          {tab === "settings" && (
            <ProfileSettingsView
              user={user}
              profile={profile}
              onRefresh={() => refreshWorkspace(false)}
              notify={notify}
            />
          )}
        </main>
      </div>

      {toast && <Toast toast={toast} onClose={() => setToast(null)} />}
    </div>
  );
}

function Toast({ toast, onClose }) {
  return (
    <div className={`toast ${toast.kind}`} role="status" aria-live="polite">
      <span style={{ flex: 1 }}>{toast.text}</span>
      <button type="button" className="btn ghost sm" onClick={onClose} aria-label="Dismiss notification">
        ✕
      </button>
    </div>
  );
}
