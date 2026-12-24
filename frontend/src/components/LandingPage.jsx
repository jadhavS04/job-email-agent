import { useState } from "react";
import { resolveApiUrl } from "../api";
import BrandLogo from "./BrandLogo";

const SAMPLE_JOBS = [
  {
    id: "sample-1",
    role: "Backend Engineer Intern (Python / FastAPI)",
    company: "Sample Tech Labs",
    location: "Bengaluru · Hybrid",
    recruiter: "talent@sampletech.example",
    status: "READY_FOR_REVIEW",
    match: 84,
    matched: ["Python", "FastAPI", "SQL", "Git"],
    missing: ["Kubernetes"],
    subject: "Application for Backend Engineer Intern — Python & FastAPI",
    body: "Hello Hiring Team,\n\nI am applying for the Backend Engineer Intern role at Sample Tech Labs. My recent work includes building REST services with Python, FastAPI, and SQL.\n\nMy PDF resume is attached for your review.\n\nBest regards,\nCandidate",
  },
  {
    id: "sample-2",
    role: "AI / ML Engineer — Applied LLM Systems",
    company: "Sample Vertex AI",
    location: "Remote · India",
    recruiter: "Not visible in screenshot (Manual review)",
    status: "NEEDS_REVIEW",
    match: 76,
    matched: ["Python", "Scikit-learn", "LLMs", "REST APIs"],
    missing: ["Terraform", "PyTorch Lightning"],
    subject: "Waiting for verified recruiter email before drafting",
    body: "Apliora AI never invents recruiter emails. Inspect the screenshot and enter a verified email if available, or mark skipped.",
  },
  {
    id: "sample-3",
    role: "Junior Data Engineer",
    company: "Sample Cloud Data",
    location: "Pune · On-site",
    recruiter: "careers@samplecloud.example",
    status: "SENT",
    match: 91,
    matched: ["Python", "SQL", "ETL", "Pandas"],
    missing: ["Apache Airflow"],
    subject: "Application for Junior Data Engineer — Sample Cloud Data",
    body: "Approved and delivered via user's connected Gmail account (gmail.send scope) with PDF resume attached.",
  },
];

const FALLBACK_PLANS = [
  { id: "free", name: "Free Starter", billing_label: "Free", daily_ai_limit: 5, monthly_ai_limit: 20, daily: 5, monthly: 20, resume_limit: 1, allowed_tones: ["formal"], model_tier: "free", csv_export: false, promo_price_inr: 0 },
  { id: "sprint", name: "Sprint Pass", billing_label: "₹79 / 7 days", duration_days: 7, daily_ai_limit: 15, monthly_ai_limit: 45, daily: 15, monthly: 45, resume_limit: 2, allowed_tones: ["formal", "startup", "direct"], model_tier: "paid", csv_export: false, promo_price_inr: 49 },
  { id: "job_seeker", name: "Job Seeker Pass", billing_label: "₹149 / month", duration_days: 30, daily_ai_limit: 20, monthly_ai_limit: 150, daily: 20, monthly: 150, resume_limit: 3, allowed_tones: ["formal", "startup", "direct"], model_tier: "paid", csv_export: false, promo_price_inr: 99 },
  { id: "pro", name: "Pro Career Agent", billing_label: "₹349 / month", duration_days: 30, daily_ai_limit: 40, monthly_ai_limit: 500, daily: 40, monthly: 500, resume_limit: null, allowed_tones: ["formal", "startup", "direct", "custom"], model_tier: "paid", csv_export: true, promo_price_inr: 249 },
];

const FAQS = [
  {
    q: "Does Apliora AI ever send recruiter emails automatically without my approval?",
    a: "No. Unattended auto-sending is turned off to protect your Gmail reputation. Every single or Pro batch send requires you to review recipients, subjects, message bodies, and your PDF attachment first.",
  },
  {
    q: "What Gmail permissions does Apliora AI request?",
    a: "Only the least-privilege https://www.googleapis.com/auth/gmail.send scope. Apliora AI cannot read your inbox, and your OAuth tokens are encrypted at rest and can be disconnected anytime.",
  },
  {
    q: "What happens if a job screenshot has no visible recruiter email?",
    a: "Apliora AI never guesses or fabricates an email address. The item is placed in Needs Attention so you can verify the screenshot and enter an email manually or skip it.",
  },
  {
    q: "Can I preview how my application email looks before emailing a recruiter?",
    a: "Yes. Use Test Send inside any draft to route a clearly labeled preview copy to your own configured test inbox before authorizing a live recruiter email.",
  },
  {
    q: "How are subscriptions and payments processed?",
    a: "Payments are processed securely through Razorpay with server-side signature verification and automated webhook reconciliation. Paid plan quotas activate immediately after verification.",
  },
];

export default function LandingPage({ plans, onOpenAuth }) {
  const [sampleIdx, setSampleIdx] = useState(0);
  const [openFaq, setOpenFaq] = useState(0);
  const [mobileMenu, setMobileMenu] = useState(false);

  const sample = SAMPLE_JOBS[sampleIdx];
  const planList = plans?.plans ? Object.values(plans.plans) : FALLBACK_PLANS;

  return (
    <div className="landing-page">
      <div className="ambient-glow" aria-hidden="true" />

      <header className="pub-nav-wrap">
        <nav className="pub-nav" aria-label="Main navigation">
          <a href="#top" className="nav-brand-link" aria-label="Apliora AI Home">
            <BrandLogo size={36} />
          </a>

          <div className={`pub-links ${mobileMenu ? "open" : ""}`}>
            <a href="#features" onClick={() => setMobileMenu(false)}>Features</a>
            <a href="#workflow" onClick={() => setMobileMenu(false)}>How It Works</a>
            <a href="#pricing" onClick={() => setMobileMenu(false)}>Pricing</a>
            <a href="#about" onClick={() => setMobileMenu(false)}>About</a>
            <a href="#faq" onClick={() => setMobileMenu(false)}>FAQ</a>
          </div>

          <div className="pub-actions">
            <button type="button" className="btn ghost" onClick={() => onOpenAuth("login")}>
              Login
            </button>
            <button type="button" className="btn primary" onClick={() => onOpenAuth("register")}>
              Get Started
            </button>
            <button
              type="button"
              className="btn ghost mobile-toggle"
              aria-label="Toggle navigation menu"
              aria-expanded={mobileMenu}
              onClick={() => setMobileMenu((v) => !v)}
            >
              ☰
            </button>
          </div>
        </nav>
      </header>

      <main id="top">
        {/* Hero */}
        <section className="hero-section">
          <div className="hero-badge">
            <span className="dot-cyan" />
            <span>Apliora AI by Agentic Data Labs · Intelligence in Action.</span>
          </div>

          <h1>Your next career move, powered by AI.</h1>

          <p className="hero-sub">
            Upload job-post screenshots from LinkedIn, WhatsApp, X, or job boards. Apliora AI extracts role
            requirements with Gemini, scores your PDF resume fit, highlights missing skills, and drafts personalized
            recruiter emails sent from your own Gmail—only after your explicit approval.
          </p>

          <div className="hero-ctas">
            <button type="button" className="btn primary lg" onClick={() => onOpenAuth("register")}>
              Get Started Free
            </button>
            <a href="#features" className="btn secondary lg">
              Explore Features
            </a>
          </div>

          <div className="trust-strip">
            <span>✓ Least-privilege Gmail OAuth (`gmail.send`)</span>
            <span>✓ Zero fabricated emails or resume claims</span>
            <span>✓ Explicit human approval & Test Send gate</span>
          </div>
        </section>

        {/* Interactive Product Preview */}
        <section className="preview-section" aria-label="Interactive dashboard preview">
          <div className="preview-shell glass-card">
            <div className="preview-header">
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <span className="window-dots" aria-hidden="true"><i /><i /><i /></span>
                <strong>Apliora AI Workspace</strong>
              </div>
              <span className="pill info">Sample Preview Data (Demo)</span>
            </div>

            <div className="preview-body">
              <aside className="preview-list" aria-label="Sample job queue">
                <div className="muted" style={{ marginBottom: 8 }}>Select a sample job capture:</div>
                {SAMPLE_JOBS.map((item, idx) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`preview-row ${idx === sampleIdx ? "active" : ""}`}
                    onClick={() => setSampleIdx(idx)}
                  >
                    <div>
                      <strong>{item.role}</strong>
                      <div className="muted">{item.company} · {item.location}</div>
                    </div>
                    <span className={`pill ${item.status}`}>{item.match}% fit</span>
                  </button>
                ))}
              </aside>

              <div className="preview-detail">
                <div className="preview-meta">
                  <div>
                    <h3 style={{ margin: 0 }}>{sample.role}</h3>
                    <div className="muted">{sample.company} · Recruiter: {sample.recruiter}</div>
                  </div>
                  <span className={`pill ${sample.status}`}>{sample.status}</span>
                </div>

                <div className="chips" style={{ marginTop: 12 }}>
                  {sample.matched.map((s) => (
                    <span key={s} className="chip match">✓ {s}</span>
                  ))}
                  {sample.missing.map((s) => (
                    <span key={s} className="chip miss">Gap: {s}</span>
                  ))}
                </div>

                <div className="preview-draft">
                  <div className="muted">Subject: <strong style={{ color: "var(--text)" }}>{sample.subject}</strong></div>
                  <pre>{sample.body}</pre>
                </div>

                <div className="actions-row">
                  <button type="button" className="btn sm" onClick={() => onOpenAuth("register")}>
                    Try with Your Own Screenshot
                  </button>
                  <span className="muted">Human approval required before any real Gmail send.</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Features */}
        <section id="features" className="pub-section">
          <div className="section-head">
            <span className="eyebrow">Built for Real Workflows</span>
            <h2>Everything required to go from job screenshot to verified send</h2>
          </div>

          <div className="feature-grid">
            {[
              ["Vision Job Extraction", "Upload PNG, JPG, or WEBP captures. Gemini extracts company, role, location, skills, and recruiter email without guessing missing addresses."],
              ["PDF Resume Fit & Skill Gaps", "Upload multiple PDF resumes, extract text with pypdf, inspect deterministic and AI skill-match scores, and see missing keywords clearly."],
              ["Truthful Email Drafting", "Generate formal, startup, direct, or custom emails grounded strictly in your uploaded resume and candidate profile."],
              ["Human Approval & Test Send", "Review recipient, subject, body, and PDF attachment. Verify formatting with Test Send before authorizing live Gmail delivery."],
              ["Anti-Burn Quota & Retry Safety", "Atomic per-image AI credit reservation prevents batch credit burn, while failed Gmail sends can be retried without re-burning AI credits."],
              ["Multi-User Tenant Isolation", "Dedicated accounts, encrypted per-user Gmail OAuth tokens, authenticated screenshot/PDF access, and server-side plan limits."],
            ].map(([title, desc]) => (
              <article key={title} className="glass-card feature-card">
                <h3>{title}</h3>
                <p className="muted">{desc}</p>
              </article>
            ))}
          </div>
        </section>

        {/* Three-step workflow */}
        <section id="workflow" className="pub-section">
          <div className="section-head">
            <span className="eyebrow">Three-Step Flow</span>
            <h2>Designed to stay fast, transparent, and under your control</h2>
          </div>

          <div className="steps-grid">
            <article className="glass-card step-card">
              <span className="step-num">01</span>
              <h3>Upload Screenshot & PDF Resume</h3>
              <p className="muted">
                Drop job screenshots from any social feed or job board. Magic-byte validation secures uploads and checks
                for duplicates.
              </p>
            </article>
            <article className="glass-card step-card">
              <span className="step-num">02</span>
              <h3>Inspect Match Score & Missing Skills</h3>
              <p className="muted">
                Gemini structures the posting, flags eligibility warnings or missing recruiter emails, and scores alignment
                against your resume.
              </p>
            </article>
            <article className="glass-card step-card">
              <span className="step-num">03</span>
              <h3>Test Send, Approve & Track</h3>
              <p className="muted">
                Edit every field, run a safe Test Send, approve delivery through your connected Gmail account, and track
                delivery status.
              </p>
            </article>
          </div>
        </section>

        {/* Pricing */}
        <section id="pricing" className="pub-section">
          <div className="section-head">
            <span className="eyebrow">Transparent Plans</span>
            <h2>Simple quotas enforced on the backend</h2>
          </div>

          <div className="pricing-grid">
            {planList.map((p) => (
              <article key={p.id} className={`glass-card plan-card ${p.id === "job_seeker" ? "featured" : ""}`}>
                <div className="plan-top">
                  <strong>{p.name}</strong>
                  {p.id === "job_seeker" && <span className="pill info">Popular</span>}
                </div>
                <div className="plan-price">{p.billing_label}</div>
                <ul className="plan-features">
                  <li>✓ {p.daily_ai_limit} AI extractions / day ({p.monthly_ai_limit} / {p.duration_days === 7 ? "7 days" : "month"})</li>
                  <li>✓ {p.daily} email sends / day ({p.monthly} / {p.duration_days === 7 ? "7 days" : "month"})</li>
                  <li>✓ {p.resume_limit ?? "Unlimited"} PDF resume(s)</li>
                  <li>✓ Tones: {(p.allowed_tones || ["formal"]).join(", ")}</li>
                  <li>✓ {p.model_tier === "paid" ? "Priority AI matching & drafting" : "Standard AI matching"}</li>
                  {p.promo_price_inr > 0 && <li>✓ Reward code unlock: ₹{p.promo_price_inr} (after 5 analyses)</li>}
                  <li>{p.id === "pro" ? "✓ Batch approve & send queue" : p.csv_export ? "✓ CSV application export" : "— Individual send approval"}</li>
                  {p.csv_export && <li>✓ CSV application history export</li>}
                </ul>
                <button
                  type="button"
                  className={`btn ${p.id === "free" ? "secondary" : "primary"} full`}
                  style={{ marginTop: "auto" }}
                  onClick={() => onOpenAuth("register")}
                >
                  {p.id === "free" ? "Start Free" : `Choose ${p.name}`}
                </button>
              </article>
            ))}
          </div>
        </section>

        {/* About & Roadmap */}
        <section id="about" className="pub-section">
          <div className="about-grid">
            <article className="glass-card">
              <span className="eyebrow">A Product by Agentic Data Labs</span>
              <h2 style={{ marginTop: 8 }}>Apliora AI — Intelligence in Action.</h2>
              <p className="muted">
                Built by <a href="https://agenticdatalabs.in" target="_blank" rel="noreferrer">Agentic Data Labs</a>,
                Apliora AI is your AI career application workspace for openings shared across LinkedIn, WhatsApp, X, and
                job boards. Every email stays grounded in your real experience and requires explicit human approval
                before touching Gmail.
              </p>
            </article>

            <article className="glass-card">
              <span className="eyebrow">Upcoming Releases</span>
              <h2 style={{ marginTop: 8 }}>What's coming next</h2>
              <p className="muted">Continuously expanding Apliora AI with focused tools for active job seekers:</p>
              <div className="chips">
                {[
                  "Smart Follow-Up Reminders",
                  "Browser Job-Capture Extension",
                  "Deadline Calendar Sync",
                  "Interview Prep Briefs",
                  "Installable Mobile PWA",
                ].map((item) => (
                  <span key={item} className="chip roadmap">Coming Soon · {item}</span>
                ))}
              </div>
            </article>
          </div>
        </section>

        {/* FAQ */}
        <section id="faq" className="pub-section">
          <div className="section-head">
            <span className="eyebrow">Questions & Safety</span>
            <h2>Frequently Asked Questions</h2>
          </div>

          <div className="faq-list">
            {FAQS.map((item, idx) => {
              const open = openFaq === idx;
              return (
                <div key={item.q} className="glass-card faq-item">
                  <button
                    type="button"
                    className="faq-trigger"
                    aria-expanded={open}
                    onClick={() => setOpenFaq(open ? -1 : idx)}
                  >
                    <span>{item.q}</span>
                    <span>{open ? "−" : "+"}</span>
                  </button>
                  {open && <p className="muted faq-answer">{item.a}</p>}
                </div>
              );
            })}
          </div>
        </section>
      </main>

      <footer className="pub-footer">
        <div className="footer-inner">
          <div>
            <BrandLogo size={30} />
            <p className="muted" style={{ marginTop: 8 }}>
              Intelligence in Action. · A product by{" "}
              <a href="https://agenticdatalabs.in" target="_blank" rel="noreferrer">Agentic Data Labs</a>
            </p>
          </div>
          <div className="footer-links">
            <a href="/privacy">Privacy Policy</a>
            <a href="/terms">Terms of Service</a>
            <a href="/refund">Refund Policy</a>
            <a href={resolveApiUrl("/docs")} target="_blank" rel="noreferrer">API Docs</a>
            <a href="mailto:hello@agenticdatalabs.in">Support</a>
          </div>
        </div>
      </footer>
    </div>
  );
}
