import { useEffect, useState } from "react";
import { api, fetchProtectedBlobUrl } from "../api";
import JobReviewEditor, { ProtectedImage, SendApprovalModal } from "./JobReviewEditor";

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

function Meter({ label, used, limit }) {
  const pct = limit ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  return (
    <div className="meter-row">
      <div className="meter-labels">
        <span>{label}</span>
        <strong>{used ?? 0} / {limit ?? "∞"}</strong>
      </div>
      <div className="progress-track">
        <div className="progress-fill" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function ProtectedPdfModal({ url, onClose }) {
  const [blobUrl, setBlobUrl] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => {
    let active = true;
    let created = "";
    fetchProtectedBlobUrl(url)
      .then((u) => {
        if (!active) {
          URL.revokeObjectURL(u);
          return;
        }
        created = u;
        setBlobUrl(u);
      })
      .catch((e) => {
        if (active) setErr(e.message);
      });
    return () => {
      active = false;
      if (created) URL.revokeObjectURL(created);
    };
  }, [url]);

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Resume Preview" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 880 }} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3 style={{ margin: 0 }}>Resume Attachment Preview</h3>
          <button type="button" className="btn ghost sm" onClick={onClose}>✕</button>
        </div>
        {err ? (
          <div className="alert danger" style={{ marginTop: 12 }}>{err}</div>
        ) : !blobUrl ? (
          <div className="skeleton-box" style={{ height: 420, marginTop: 12 }} />
        ) : (
          <iframe
            src={blobUrl}
            title="Resume Preview"
            style={{ width: "100%", height: "70vh", border: "1px solid var(--border)", borderRadius: 10, marginTop: 12 }}
          />
        )}
      </div>
    </div>
  );
}

export function OverviewView({ loading, jobs, usage, analytics, resumes, profile, onNavigate }) {
  if (loading) {
    return (
      <div className="stack">
        <div className="kpi-grid">
          {[1, 2, 3, 4, 5].map((i) => <div key={i} className="glass-card skeleton-box" style={{ height: 92 }} />)}
        </div>
        <div className="grid-2">
          <div className="glass-card skeleton-box" style={{ height: 260 }} />
          <div className="glass-card skeleton-box" style={{ height: 260 }} />
        </div>
      </div>
    );
  }

  const ready = jobs.filter((j) => j.status === "READY_FOR_REVIEW").length;
  const sent = jobs.filter((j) => j.status === "SENT").length;
  const attention = jobs.filter((j) => ["NEEDS_REVIEW", "FAILED", "DELIVERY_UNCERTAIN", "RETRY_REQUIRED"].includes(j.status)).length;
  const scored = jobs.filter((j) => typeof j.match_score === "number");
  const avgScore = scored.length ? Math.round(scored.reduce((a, b) => a + b.match_score, 0) / scored.length) : "—";
  const breakdown = Object.entries(analytics?.status_breakdown || {});

  return (
    <div className="stack">
      {!profile.trim() && resumes.length === 0 && (
        <div className="alert warn" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <span>Upload a PDF resume or complete your Candidate Profile before running job analysis.</span>
          <button type="button" className="btn sm primary" onClick={() => onNavigate("resumes")}>
            Open Resume Library
          </button>
        </div>
      )}

      <section className="kpi-grid">
        <div className="glass-card kpi"><span className="kpi-value">{jobs.length}</span><span className="muted">Total Applications</span></div>
        <div className="glass-card kpi"><span className="kpi-value">{ready}</span><span className="muted">Drafts Ready</span></div>
        <div className="glass-card kpi"><span className="kpi-value">{sent}</span><span className="muted">Sent via Gmail</span></div>
        <div className="glass-card kpi"><span className="kpi-value">{attention}</span><span className="muted">Needs Attention</span></div>
        <div className="glass-card kpi"><span className="kpi-value">{avgScore === "—" ? "—" : `${avgScore}%`}</span><span className="muted">Avg Resume Fit</span></div>
      </section>

      <div className="grid-2">
        <section className="glass-card">
          <div className="card-head">
            <h2 style={{ margin: 0 }}>AI Credits & Quota Usage</h2>
            <span className="pill info">{usage?.plan_name || "Free Starter"}</span>
          </div>
          <div className="stack-sm" style={{ marginTop: 14 }}>
            <Meter label="Daily AI extraction credits" used={usage?.daily_ai_used ?? 0} limit={usage?.daily_ai_limit ?? 5} />
            <Meter label="Period AI extraction credits" used={usage?.monthly_ai_used ?? 0} limit={usage?.monthly_ai_limit ?? 20} />
            <Meter label="Daily email sends" used={usage?.daily_used ?? 0} limit={usage?.daily_limit ?? 5} />
            <Meter label="Period email sends" used={usage?.monthly_used ?? 0} limit={usage?.monthly_limit ?? 20} />
          </div>
        </section>

        <section className="glass-card">
          <div className="card-head">
            <h2 style={{ margin: 0 }}>Pipeline Distribution</h2>
            <button type="button" className="btn sm secondary" onClick={() => onNavigate("analyze")}>
              + Analyze Job
            </button>
          </div>
          {breakdown.length === 0 ? (
            <div className="empty-state">
              <p className="muted">No job screenshots analyzed yet.</p>
              <button type="button" className="btn primary sm" onClick={() => onNavigate("analyze")}>
                Upload First Screenshot
              </button>
            </div>
          ) : (
            <div className="stack-sm" style={{ marginTop: 14 }}>
              {breakdown.map(([status, count]) => (
                <Meter key={status} label={status} used={count} limit={jobs.length || 1} />
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="glass-card">
        <div className="card-head">
          <h2 style={{ margin: 0 }}>Recent Applications</h2>
          <button type="button" className="btn sm secondary" onClick={() => onNavigate("pipeline")}>
            Open Full Pipeline
          </button>
        </div>
        {jobs.length === 0 ? (
          <p className="muted" style={{ marginTop: 12 }}>Your recent job analyses and drafted emails will appear here.</p>
        ) : (
          <div className="table-wrap" style={{ marginTop: 12 }}>
            <table>
              <thead>
                <tr><th>Role</th><th>Company</th><th>Recruiter</th><th>Match</th><th>Status</th></tr>
              </thead>
              <tbody>
                {jobs.slice(0, 6).map((j) => (
                  <tr key={j.id}>
                    <td>{j.role || j.filename}</td>
                    <td>{j.company || "—"}</td>
                    <td>{j.recruiter_email || "Missing"}</td>
                    <td>{typeof j.match_score === "number" ? `${j.match_score}%` : "—"}</td>
                    <td><span className={`pill ${j.status}`}>{j.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export function JobAnalysisView({ jobs, resumes, usage, onUploaded, onOpenPipeline, notify }) {
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [resumeId, setResumeId] = useState("");
  const [tone, setTone] = useState("formal");
  const [drag, setDrag] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [lastResult, setLastResult] = useState(null);

  const activeResume = resumes.find((r) => r.is_active) || resumes[0];
  const effectiveResumeId = resumeId || activeResume?.id || "";
  const inProgress = jobs.filter((j) => ["QUEUED", "EXTRACTING", "GENERATING"].includes(j.status));

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!selectedFiles.length) return;
    setUploading(true);
    try {
      const res = await api.uploadScreenshots(selectedFiles, effectiveResumeId || null, tone);
      setLastResult(res);
      setSelectedFiles([]);
      await onUploaded(`Queued ${res.uploaded} screenshot(s); skipped ${res.skipped.length}.`);
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="stack">
      <section className="glass-card">
        <div className="card-head">
          <div>
            <h2 style={{ margin: 0 }}>Job Screenshot Analysis</h2>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              Upload PNG, JPG, or WEBP captures (max {usage?.max_batch_upload ?? 5} files per batch on {usage?.plan_name || "Free Starter"}).
            </p>
          </div>
          <span className="pill info">
            AI Credits Today: {usage?.daily_ai_used ?? 0}/{usage?.daily_ai_limit ?? 5}
          </span>
        </div>

        <form onSubmit={handleUpload} style={{ marginTop: 16 }}>
          <label
            className={`dropzone ${drag ? "over" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); setSelectedFiles([...e.dataTransfer.files]); }}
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
                ? `${selectedFiles.length} screenshot(s) ready`
                : "Drop job screenshots here or click to browse"}
            </strong>
            <div className="muted" style={{ marginTop: 6 }}>
              {selectedFiles.map((f) => f.name).join(", ") || "LinkedIn, WhatsApp, X, Naukri, or company career screenshots"}
            </div>
          </label>

          <div className="grid-2" style={{ marginTop: 14 }}>
            <div className="field">
              <label>Resume Profile for Matching</label>
              <select value={effectiveResumeId} onChange={(e) => setResumeId(e.target.value)}>
                <option value="">Candidate profile text only</option>
                {resumes.map((r) => (
                  <option key={r.id} value={r.id}>{r.filename} {r.is_active ? "(Default)" : ""}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Email Draft Tone</label>
              <select value={tone} onChange={(e) => setTone(e.target.value)}>
                {(usage?.allowed_tones || ["formal"]).map((t) => (
                  <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="actions-row">
            <button type="submit" className="btn primary" disabled={uploading || selectedFiles.length === 0}>
              {uploading ? "Uploading & Queuing..." : "Analyze & Draft"}
            </button>
            <button type="button" className="btn secondary" onClick={onOpenPipeline}>
              Review Drafts in Pipeline
            </button>
          </div>
        </form>

        {lastResult && lastResult.skipped?.length > 0 && (
          <div className="alert warn" style={{ marginTop: 14 }}>
            <strong>Skipped files ({lastResult.skipped.length}):</strong>
            <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
              {lastResult.skipped.slice(0, 8).map((s, i) => (
                <li key={`${s.filename}-${i}`}>{s.filename}: {s.reason}</li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section className="glass-card">
        <h3 style={{ marginTop: 0 }}>Active Processing Queue ({inProgress.length})</h3>
        {inProgress.length === 0 ? (
          <p className="muted">No screenshots currently queued. Completed analyses appear in Email Drafts & Pipeline.</p>
        ) : (
          <div className="stack-sm">
            {inProgress.map((j) => (
              <div key={j.id} className="glass-inset" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span>{j.filename}</span>
                <span className="pill info">{j.status}</span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function BatchSendModal({ selectedJobs, health, gmail, onClose, onDone, notify }) {
  const [confirmed, setConfirmed] = useState(false);
  const [sending, setSending] = useState(false);

  const handleBatchSend = async () => {
    if (!gmail?.connected) {
      notify("Connect your Gmail account in Integrations before sending.", "error");
      return;
    }
    setSending(true);
    let sent = 0;
    let failed = 0;
    for (const job of selectedJobs) {
      try {
        await api.send(job.id, false);
        sent += 1;
      } catch (err) {
        failed += 1;
        notify(`${job.company || job.role}: ${err.message}`, "error");
      }
    }
    setSending(false);
    if (sent > 0) {
      notify(`Batch complete: ${sent} sent${failed ? `, ${failed} skipped/failed` : ""}.`, "success");
    }
    await onDone();
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Batch Approve & Send" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h2 style={{ margin: 0 }}>Pro Batch Approve &amp; Send ({selectedJobs.length})</h2>
          <button type="button" className="btn ghost sm" onClick={onClose}>✕</button>
        </div>

        {health?.dry_run && (
          <div className="alert warn" style={{ marginTop: 12 }}>
            <strong>Safe Sandbox Mode is active.</strong> Live recruiter sending is paused in this environment.
          </div>
        )}

        <div className="stack-sm" style={{ marginTop: 14, maxHeight: 280, overflowY: "auto" }}>
          {selectedJobs.map((j) => (
            <div key={j.id} className="glass-inset">
              <div><strong>{j.company || "Company"} — {j.role || j.filename}</strong></div>
              <div className="muted">To: {j.recruiter_email} · Attachment: {j.resume_filename || "Default PDF"}</div>
              <div className="muted">Subject: {j.subject}</div>
            </div>
          ))}
        </div>

        <label className="check-confirm">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          <span>I reviewed all recipients, subjects, and attached resumes above and approve sending this batch via Gmail.</span>
        </label>

        <div className="actions-row" style={{ justifyContent: "flex-end", marginTop: 16 }}>
          <button type="button" className="btn secondary" onClick={onClose}>Cancel</button>
          <button type="button" className="btn success" disabled={!confirmed || sending} onClick={handleBatchSend}>
            {sending ? "Sending Batch..." : `Approve & Send ${selectedJobs.length} Email(s)`}
          </button>
        </div>
      </div>
    </div>
  );
}

export function PipelineView({ jobs, resumes, usage, health, gmail, prefs, onRefresh, onOpenBilling, notify }) {
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [openId, setOpenId] = useState(null);
  const [selectedJobDetail, setSelectedJobDetail] = useState(null);
  const [sendModalJob, setSendModalJob] = useState(null);
  const [batchModalOpen, setBatchModalOpen] = useState(false);
  const [selectedIds, setSelectedIds] = useState([]);
  const [resumePreviewUrl, setResumePreviewUrl] = useState("");

  const isPro = usage?.plan === "pro";
  const batchEnabled = isPro && (prefs?.batchMode ?? true);

  const filtered = jobs.filter((j) => {
    if (statusFilter !== "ALL" && j.status !== statusFilter) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      const hay = `${j.company} ${j.role} ${j.recruiter_email} ${j.filename}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const readyInView = filtered.filter((j) => j.status === "READY_FOR_REVIEW" && j.recruiter_email);
  const selectedReadyJobs = readyInView.filter((j) => selectedIds.includes(j.id));

  const toggleSelect = (jobId) => {
    setSelectedIds((prev) => (prev.includes(jobId) ? prev.filter((id) => id !== jobId) : [...prev, jobId]));
  };

  const toggleOpen = async (jobId) => {
    if (openId === jobId) {
      setOpenId(null);
      setSelectedJobDetail(null);
      return;
    }
    setOpenId(jobId);
    try {
      setSelectedJobDetail(await api.getJob(jobId));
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
      a.download = "apliora_applications.csv";
      a.click();
      URL.revokeObjectURL(url);
      notify("CSV exported.", "success");
    } catch (err) {
      notify(err.message, "error");
    }
  };

  return (
    <div className="stack">
      <div className="glass-card">
        <div className="filter-bar">
          <div className="filter-pills">
            {STATUS_FILTERS.map((f) => (
              <button
                key={f.key}
                type="button"
                className={`filter-pill ${statusFilter === f.key ? "active" : ""}`}
                onClick={() => setStatusFilter(f.key)}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <input
              placeholder="Search company, role, email..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="search-input"
            />
            {readyInView.length > 0 && (
              batchEnabled ? (
                <>
                  <button
                    type="button"
                    className="btn sm secondary"
                    onClick={() =>
                      setSelectedIds(
                        selectedReadyJobs.length === readyInView.length ? [] : readyInView.map((j) => j.id)
                      )
                    }
                  >
                    {selectedReadyJobs.length === readyInView.length ? "Clear Selection" : `Select Ready (${readyInView.length})`}
                  </button>
                  <button
                    type="button"
                    className="btn sm primary"
                    disabled={selectedReadyJobs.length === 0 || !gmail?.connected}
                    onClick={() => setBatchModalOpen(true)}
                  >
                    Batch Send ({selectedReadyJobs.length})
                  </button>
                </>
              ) : !isPro ? (
                <button
                  type="button"
                  className="btn sm secondary"
                  onClick={() => {
                    notify("Batch Queue Send is included in Pro Career Agent.", "info");
                    onOpenBilling?.();
                  }}
                >
                  Batch Send (Pro)
                </button>
              ) : null
            )}
            <button type="button" className="btn sm secondary" onClick={handleExportCsv}>
              Export CSV {!usage?.csv_export && "(Pro)"}
            </button>
          </div>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="glass-card empty-state">
          <p className="muted">No applications match your current filter.</p>
        </div>
      ) : (
        <div className="stack-sm">
          {filtered.map((j) => {
            const detail = openId === j.id && selectedJobDetail ? selectedJobDetail : j;
            const canBatchCheck = batchEnabled && j.status === "READY_FOR_REVIEW" && Boolean(j.recruiter_email);
            return (
              <article key={j.id} className="glass-card">
                <div className="job-head">
                  <div className="job-summary">
                    {canBatchCheck && (
                      <input
                        type="checkbox"
                        aria-label={`Select ${j.role || j.filename}`}
                        checked={selectedIds.includes(j.id)}
                        onChange={() => toggleSelect(j.id)}
                      />
                    )}
                    <ProtectedImage src={j.image_url} alt="Screenshot thumbnail" className="thumb" />
                    <div>
                      <strong>{j.role || j.filename}</strong>
                      <div className="muted">
                        {j.company || "Company unknown"} · {j.recruiter_email || "No verified recruiter email"} ·{" "}
                        {j.location || "Location unspecified"}
                      </div>
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <span className="pill">Match: {typeof j.match_score === "number" ? `${j.match_score}/100` : "—"}</span>
                    <span className={`pill ${j.status}`}>{j.status}</span>
                    <button type="button" className="btn sm secondary" onClick={() => toggleOpen(j.id)}>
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
                      setSelectedJobDetail(await api.getJob(j.id));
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

      {batchModalOpen && (
        <BatchSendModal
          selectedJobs={selectedReadyJobs}
          health={health}
          gmail={gmail}
          onClose={() => setBatchModalOpen(false)}
          onDone={async () => {
            setBatchModalOpen(false);
            setSelectedIds([]);
            await onRefresh();
          }}
          notify={notify}
        />
      )}

      {resumePreviewUrl && <ProtectedPdfModal url={resumePreviewUrl} onClose={() => setResumePreviewUrl("")} />}
    </div>
  );
}

export function ResumeLibraryView({ resumes, usage, onRefresh, notify }) {
  const [busy, setBusy] = useState(false);
  const [previewUrl, setPreviewUrl] = useState("");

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
    <div className="stack">
      <section className="glass-card">
        <div className="card-head">
          <div>
            <h2 style={{ margin: 0 }}>Resume Library ({resumes.length} / {usage?.resume_limit ?? "Unlimited"})</h2>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              PDF resumes are stored privately per user and parsed with pypdf for skill matching and attachments.
            </p>
          </div>
          <label className="btn primary sm" style={{ cursor: "pointer" }}>
            <input type="file" accept="application/pdf,.pdf" style={{ display: "none" }} onChange={handleResumeUpload} disabled={busy} />
            {busy ? "Uploading..." : "+ Upload PDF Resume"}
          </label>
        </div>

        {resumes.length === 0 ? (
          <div className="empty-state">
            <p className="muted">No PDF resumes uploaded yet. Upload your primary resume to unlock skill-gap scoring and email attachments.</p>
          </div>
        ) : (
          <div className="stack-sm" style={{ marginTop: 16 }}>
            {resumes.map((r) => (
              <div key={r.id} className="glass-inset">
                <div className="card-head">
                  <strong>
                    {r.filename} {r.is_active && <span className="pill ok" style={{ marginLeft: 8 }}>Default</span>}
                  </strong>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button type="button" className="btn sm secondary" onClick={() => setPreviewUrl(r.preview_url)}>
                      Preview PDF
                    </button>
                    {!r.is_active && (
                      <button
                        type="button"
                        className="btn sm secondary"
                        onClick={async () => {
                          await api.activateResume(r.id);
                          await onRefresh();
                        }}
                      >
                        Set Default
                      </button>
                    )}
                    <button
                      type="button"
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
                  <p className="muted" style={{ margin: "10px 0 0", whiteSpace: "pre-wrap" }}>
                    {r.preview_text.slice(0, 260)}...
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {previewUrl && <ProtectedPdfModal url={previewUrl} onClose={() => setPreviewUrl("")} />}
    </div>
  );
}

function ToggleSwitch({ checked, disabled, onChange, label }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={Boolean(checked)}
      aria-label={label}
      disabled={disabled}
      className={`switch-btn ${checked ? "on" : ""}`}
      onClick={() => onChange(!checked)}
    >
      <span className="switch-knob" />
    </button>
  );
}

export function IntegrationsView({ gmail, modelInfo, health, usage, prefs, onUpdatePref, onOpenBilling, onRefresh, notify }) {
  const isPro = usage?.plan === "pro";
  return (
    <div className="grid-2">
      <section className="glass-card">
        <div className="card-head">
          <h2 style={{ margin: 0 }}>Gmail OAuth Integration</h2>
          <span className={`pill ${gmail?.connected ? "ok" : "warn"}`}>
            {gmail?.connected ? "Connected" : "Not Connected"}
          </span>
        </div>
        <p className="muted" style={{ marginTop: 10 }}>
          Least-privilege sending permission (`gmail.send`). Credentials are encrypted per account and can be revoked anytime.
        </p>
        {gmail?.google_email && (
          <p className="muted">Account: <strong>{gmail.google_email}</strong></p>
        )}
        <div className="actions-row">
          {gmail?.connected ? (
            <button
              type="button"
              className="btn danger"
              onClick={async () => {
                await api.gmailDisconnect();
                await onRefresh();
                notify("Gmail disconnected.");
              }}
            >
              Disconnect Gmail
            </button>
          ) : (
            <button
              type="button"
              className="btn primary"
              onClick={async () => {
                try {
                  const data = await api.gmailConnectUrl();
                  window.location.href = data.authorization_url;
                } catch (err) {
                  notify(err.message, "error");
                }
              }}
            >
              Connect Gmail Account
            </button>
          )}
        </div>
      </section>

      <section className="glass-card">
        <div className="card-head">
          <h2 style={{ margin: 0 }}>Delivery &amp; Workspace Controls</h2>
          <span className={`pill ${health?.dry_run ? "warn" : "ok"}`}>
            {health?.dry_run ? "Sandbox Mode" : "Live Delivery"}
          </span>
        </div>
        <div className="stack-sm" style={{ marginTop: 14 }}>
          <div className="glass-inset control-row">
            <div>
              <strong>Human Approval Before Sending</strong>
              <div className="muted">Protects your Gmail account from accidental or unverified sends.</div>
            </div>
            <span className="pill ok">Always ON</span>
          </div>

          <div className="glass-inset control-row">
            <div>
              <strong>Pre-Send Test Reminder</strong>
              <div className="muted">Remind to run a safe inbox preview before emailing a new recruiter.</div>
            </div>
            <ToggleSwitch
              label="Toggle pre-send test reminder"
              checked={prefs?.testReminder ?? true}
              onChange={(val) => {
                onUpdatePref?.("testReminder", val);
                notify(`Pre-send test reminder ${val ? "enabled" : "disabled"}.`);
              }}
            />
          </div>

          <div className="glass-inset control-row">
            <div>
              <strong>Batch Review &amp; Send Queue {isPro ? "" : "(Pro)"}</strong>
              <div className="muted">
                {isPro
                  ? "Select multiple verified drafts in Pipeline and send together with one review."
                  : "Approve and send multiple verified applications together with Pro Career Agent."}
              </div>
            </div>
            {isPro ? (
              <ToggleSwitch
                label="Toggle Pro batch review mode"
                checked={prefs?.batchMode ?? true}
                onChange={(val) => {
                  onUpdatePref?.("batchMode", val);
                  notify(`Batch review queue ${val ? "enabled" : "disabled"}.`);
                }}
              />
            ) : (
              <button type="button" className="btn sm primary" onClick={onOpenBilling}>
                Upgrade
              </button>
            )}
          </div>

          <div className="glass-inset control-row">
            <div>
              <strong>AI Processing Tier</strong>
              <div className="muted">Optimized automatically for your active subscription plan.</div>
            </div>
            <span className="pill info">{modelInfo?.tier === "paid" ? "Priority AI Engine" : "Standard AI Engine"}</span>
          </div>
        </div>
      </section>
    </div>
  );
}

export function BillingView({ plans, usage, history, onRefresh, notify }) {
  const [busyPlan, setBusyPlan] = useState("");
  const [rewardData, setRewardData] = useState(null);
  const [promoCode, setPromoCode] = useState("");
  const catalog = plans?.plans ? Object.values(plans.plans) : [];
  const activePlan = usage?.plan || "free";

  useEffect(() => {
    api
      .billingReward()
      .then((data) => {
        setRewardData(data);
        if (data.reward?.status === "issued" && data.reward.code) {
          setPromoCode((prev) => prev || data.reward.code);
        } else if (data.reward?.status && data.reward.status !== "issued") {
          setPromoCode("");
        }
      })
      .catch(() => {});
  }, [usage?.plan, history?.payments?.length]);

  const startCheckout = async (planId) => {
    setBusyPlan(planId);
    try {
      const orderData = await api.createOrder(planId, promoCode);
      const loaded = await loadRazorpayScript();
      if (!loaded || !window.Razorpay) {
        notify(`Order ${orderData.order.id} created, but Razorpay Checkout JS could not load.`, "error");
        return;
      }
      const rzp = new window.Razorpay({
        key: orderData.key_id,
        amount: orderData.order.amount,
        currency: orderData.order.currency,
        name: "Apliora AI",
        description: `Upgrade to ${planId} plan${orderData.promo_applied ? " with reward discount" : ""}`,
        order_id: orderData.order.id,
        handler: async (response) => {
          try {
            const verified = await api.verifyPayment(response);
            notify(`Payment verified! Active plan: ${verified.plan}.`, "success");
            await onRefresh();
          } catch (err) {
            try {
              await api.reconcileBilling();
              await onRefresh();
              notify("Payment confirmed and plan updated.", "success");
            } catch {
              notify(err.message, "error");
            }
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
    <div className="stack">
      <div className="glass-card card-head">
        <div>
          <h2 style={{ margin: 0 }}>Subscription &amp; Billing</h2>
          <p className="muted" style={{ margin: "4px 0 0" }}>
            Current plan: <strong>{usage?.plan_name}</strong>
            {usage?.subscription?.expires_at && ` · Valid until ${new Date(usage.subscription.expires_at).toLocaleDateString()}`}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button
            type="button"
            className="btn sm secondary"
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
              type="button"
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

      <section className="glass-card">
        <div className="card-head">
          <div>
            <h3 style={{ margin: 0 }}>Screenshot Unlock Reward</h3>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              {rewardData
                ? `${Math.min(rewardData.successful_screenshots, 5)} / ${rewardData.required} completed job screenshot analyses${
                    rewardData.remaining > 0 ? ` · ${rewardData.remaining} more to unlock a 7-day discount code` : " · Reward unlocked!"
                  }`
                : "Loading reward progress..."}
            </p>
          </div>
          {rewardData?.reward?.status && (
            <span className={`pill ${rewardData.reward.status === "issued" ? "ok" : "info"}`}>
              {rewardData.reward.status}
            </span>
          )}
        </div>

        {rewardData?.reward?.status === "issued" && (
          <div className="alert success" style={{ marginTop: 12 }}>
            <strong>Your personal 7-day reward code</strong>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginTop: 8 }}>
              <code>{rewardData.reward.code}</code>
              <button
                type="button"
                className="btn sm secondary"
                onClick={() => {
                  navigator.clipboard?.writeText(rewardData.reward.code);
                  notify("Reward code copied.", "success");
                }}
              >
                Copy Code
              </button>
              <span className="muted">Expires {new Date(rewardData.reward.expires_at).toLocaleString()}</span>
            </div>
            <p className="muted" style={{ margin: "6px 0 0" }}>One-time use, bound to your account.</p>
          </div>
        )}
        {rewardData?.reward?.status === "redeemed" && (
          <p className="muted" style={{ marginTop: 10 }}>Your account reward code has been redeemed.</p>
        )}
        {rewardData?.reward?.status === "expired" && (
          <p className="muted" style={{ marginTop: 10 }}>Your 7-day reward code has expired.</p>
        )}

        <div className="field" style={{ marginTop: 12, marginBottom: 0 }}>
          <label>Apply reward code (optional)</label>
          <input
            value={promoCode}
            onChange={(e) => setPromoCode(e.target.value.toUpperCase())}
            placeholder="JEA-XXXXXXXXXXXX"
          />
          <span className="muted">Eligible reward pricing: Sprint ₹49 · Job Seeker ₹99 · Pro ₹249.</span>
        </div>
      </section>

      <div className="pricing-grid">
        {catalog.map((p) => {
          const isCurrent = p.id === activePlan;
          const hasPromo = Boolean(promoCode.trim()) && rewardData?.reward?.status === "issued" && p.promo_price_inr > 0;
          return (
            <div key={p.id} className={`glass-card plan-card ${isCurrent ? "featured" : ""}`}>
              <div className="plan-top">
                <strong>{p.name}</strong>
                {isCurrent && <span className="pill ok">Current</span>}
              </div>
              <div className="plan-price">{p.billing_label}</div>
              <ul className="plan-features">
                <li>✓ {p.daily_ai_limit} AI extractions / day ({p.monthly_ai_limit} / {p.duration_days === 7 ? "7 days" : "month"})</li>
                <li>✓ {p.daily} emails / day ({p.monthly} / {p.duration_days === 7 ? "7 days" : "month"})</li>
                <li>✓ {p.resume_limit ?? "Unlimited"} PDF resume(s)</li>
                <li>✓ Tones: {p.allowed_tones.join(", ")}</li>
                <li>✓ {p.model_tier === "paid" ? "Priority AI matching & drafting" : "Standard AI matching"}</li>
                {p.promo_price_inr > 0 && <li>✓ Reward price with code: ₹{p.promo_price_inr}</li>}
                <li>{p.id === "pro" ? "✓ Batch approve & send queue" : "— Individual send approval"}</li>
                <li>{p.csv_export ? "✓ CSV export included" : "— No CSV export"}</li>
              </ul>
              {p.id !== "free" && (
                <button
                  type="button"
                  className="btn primary full"
                  style={{ marginTop: "auto" }}
                  disabled={busyPlan === p.id || isCurrent}
                  onClick={() => startCheckout(p.id)}
                >
                  {isCurrent
                    ? "Active Plan"
                    : busyPlan === p.id
                    ? "Starting Checkout..."
                    : hasPromo
                    ? `Upgrade (₹${p.promo_price_inr} with code)`
                    : `Upgrade (${p.billing_label})`}
                </button>
              )}
            </div>
          );
        })}
      </div>

      <section className="glass-card">
        <h3 style={{ marginTop: 0 }}>Payment History</h3>
        {history.payments.length === 0 ? (
          <p className="muted">No payment orders recorded yet.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Order ID</th><th>Plan</th><th>Amount</th><th>Status</th><th>Created</th></tr>
              </thead>
              <tbody>
                {history.payments.map((pay) => (
                  <tr key={pay.id}>
                    <td>{pay.id}</td>
                    <td>{pay.plan_id}</td>
                    <td>₹{(pay.amount / 100).toFixed(2)}</td>
                    <td><span className={`pill ${pay.status === "PAID" ? "ok" : pay.status === "FAILED" ? "danger" : "info"}`}>{pay.status}</span></td>
                    <td>{new Date(pay.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export function ProfileSettingsView({ user, profile, onRefresh, notify }) {
  const [text, setText] = useState(profile);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setText(profile);
  }, [profile]);

  return (
    <div className="grid-2">
      <section className="glass-card">
        <h2 style={{ marginTop: 0 }}>Candidate Profile</h2>
        <p className="muted">
          Apliora AI uses only facts explicitly present in your Candidate Profile and uploaded PDF resumes.
        </p>
        <div className="field">
          <textarea rows={14} value={text} onChange={(e) => setText(e.target.value)} placeholder="Add your skills, education, internships, and projects..." />
        </div>
        <button
          type="button"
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

      <section className="glass-card">
        <h2 style={{ marginTop: 0 }}>Account Settings</h2>
        <div className="stack-sm">
          <div className="glass-inset"><strong>Name:</strong> {user.name}</div>
          <div className="glass-inset"><strong>Email:</strong> {user.email}</div>
          <div className="glass-inset"><strong>Status:</strong> {user.account_status}</div>
        </div>
      </section>
    </div>
  );
}

export function LegalDocumentView({ path }) {
  const clean = path.replace(/\/+$/, "");
  const isTerms = clean === "/terms";
  const isRefund = clean === "/refund";
  return (
    <div className="legal-page">
      <article className="glass-card legal-card stack">
        <div className="card-head">
          <h1 style={{ margin: 0 }}>
            {isTerms
              ? "Terms of Service — Apliora AI"
              : isRefund
              ? "Cancellation & Refund Policy — Apliora AI"
              : "Privacy Policy — Apliora AI"}
          </h1>
          <a href="/" className="btn sm secondary">← Back to Apliora AI</a>
        </div>
        {isTerms ? (
          <div className="stack-sm muted">
            <p>Apliora AI, a product by Agentic Data Labs (<code>apliora.agenticdatalabs.in</code>), is an AI-assisted career application workspace.</p>
            <p>You retain full ownership of your uploaded PDF resumes, job screenshots, and outreach messages. You are responsible for reviewing every recipient address, subject line, body, and attachment prior to approving Gmail delivery.</p>
            <p>Plan quotas (daily AI extractions, email sends, and pass validity) are enforced per active subscription tier. Paid plans can be cancelled anytime from Subscription &amp; Billing.</p>
          </div>
        ) : isRefund ? (
          <div className="stack-sm muted">
            <p>Subscriptions and 7-day Sprint Passes on Apliora AI activate immediately upon verified Razorpay payment.</p>
            <p>You can cancel recurring plans anytime from Subscription &amp; Billing to prevent future charges. If you experience a duplicate charge or technical billing error, email <a href="mailto:hello@agenticdatalabs.in">hello@agenticdatalabs.in</a> with your Razorpay Order ID within 7 days for review.</p>
          </div>
        ) : (
          <div className="stack-sm muted">
            <p>Apliora AI by Agentic Data Labs (<code>apliora.agenticdatalabs.in</code>) stores only the account details, candidate profile, PDF resumes, job screenshots, and drafts you upload.</p>
            <p><strong>Google Gmail API Limited Use:</strong> When you connect Gmail, Apliora AI requests only <code>https://www.googleapis.com/auth/gmail.send</code> to deliver emails you explicitly review and approve. We never read your inbox, sell your data, or send unattended emails. OAuth tokens are encrypted at rest and can be disconnected anytime.</p>
            <p><strong>AI &amp; Billing:</strong> Screenshots and resumes are processed via Google Gemini solely for extraction, matching, and drafting. Payments are processed by Razorpay; we never store card or banking credentials.</p>
          </div>
        )}
      </article>
    </div>
  );
}
