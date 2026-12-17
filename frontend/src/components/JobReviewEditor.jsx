import { useEffect, useState } from "react";
import { api, fetchProtectedBlobUrl } from "../api";

export function ProtectedImage({ src, alt, className }) {
  const [blobUrl, setBlobUrl] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    let created = "";
    setFailed(false);
    fetchProtectedBlobUrl(src)
      .then((url) => {
        if (!active) {
          URL.revokeObjectURL(url);
          return;
        }
        created = url;
        setBlobUrl(url);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
      if (created) URL.revokeObjectURL(created);
    };
  }, [src]);

  if (failed) return <div className="skeleton-box" style={{ display: "grid", placeItems: "center" }}>Preview unavailable</div>;
  if (!blobUrl) return <div className="skeleton-box" aria-label="Loading screenshot" />;
  return <img src={blobUrl} alt={alt} className={className} />;
}

export function SendApprovalModal({ job, health, onClose, onSent, notify }) {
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
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Approve Outgoing Email" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h2 style={{ margin: 0 }}>Confirm & Approve Outgoing Email</h2>
          <button type="button" className="btn ghost sm" onClick={onClose}>✕</button>
        </div>

        {health?.dry_run && (
          <div className="alert warn" style={{ marginTop: 12 }}>
            <strong>Safe Sandbox Mode is active.</strong> Live recruiter sending is paused in this environment — use{" "}
            <strong>Test Send</strong> to verify formatting in your inbox.
          </div>
        )}

        {dupWarning && (
          <div className="alert danger" style={{ marginTop: 12 }}>
            {dupWarning}
            <label style={{ display: "flex", gap: 8, marginTop: 8 }}>
              <input type="checkbox" checked={confirmDup} onChange={(e) => setConfirmDup(e.target.checked)} />
              <span>Yes, send anyway despite 30-day duplicate alert</span>
            </label>
          </div>
        )}

        <div className="glass-inset" style={{ marginTop: 14 }}>
          <div><strong>To:</strong> {job.recruiter_email}</div>
          <div><strong>Company / Role:</strong> {job.company || "—"} — {job.role || "—"}</div>
          <div><strong>Attachment:</strong> {job.resume_filename || "None"}</div>
          <div><strong>Subject:</strong> {job.subject}</div>
          <pre className="email-preview-pre">{job.body}</pre>
        </div>

        <label className="check-confirm">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          <span>I reviewed the recipient, subject, message, and resume attachment and explicitly approve sending.</span>
        </label>

        <div className="actions-row" style={{ justifyContent: "flex-end", marginTop: 16 }}>
          <button type="button" className="btn secondary" onClick={onClose}>Cancel</button>
          <button type="button" className="btn success" disabled={!confirmed || sending} onClick={handleSend}>
            {sending ? "Sending..." : "Approve & Send Now"}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function JobReviewEditor({
  job,
  resumes,
  usage,
  gmail,
  onPreviewResume,
  onOpenSendModal,
  onRefresh,
  notify,
}) {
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
        <h3 style={{ marginTop: 0 }}>Original Screenshot & Skill Fit</h3>
        <ProtectedImage src={job.image_url} alt="Uploaded job post" className="screenshot-frame" />

        <div style={{ marginTop: 14 }}>
          <div className="muted"><strong>Matching Skills</strong></div>
          <div className="chips">
            {(job.matching_skills || []).length ? (
              job.matching_skills.map((s) => <span key={s} className="chip match">✓ {s}</span>)
            ) : (
              <span className="muted">None detected yet</span>
            )}
          </div>

          <div className="muted" style={{ marginTop: 10 }}><strong>Missing / Gap Skills</strong></div>
          <div className="chips">
            {(job.missing_skills || []).length ? (
              job.missing_skills.map((s) => <span key={s} className="chip miss">{s}</span>)
            ) : (
              <span className="muted">No missing skills flagged</span>
            )}
          </div>
        </div>

        {(job.deliveries || []).length > 0 && (
          <div style={{ marginTop: 16 }}>
            <strong>Delivery History</strong>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>#</th><th>Status</th><th>Recipient</th><th>Gmail ID</th></tr>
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
          </div>
        )}
      </div>

      <div>
        {job.error && <div className="alert warn" style={{ marginBottom: 12 }}>{job.error}</div>}

        {job.status === "DELIVERY_UNCERTAIN" && (
          <div className="alert danger" style={{ marginBottom: 12 }}>
            Delivery is uncertain. Check your Gmail Sent folder first, then confirm:
            <div className="actions-row">
              <button
                type="button"
                className="btn sm success"
                disabled={busy}
                onClick={() => runAction(() => api.resolveUncertain(job.id, "sent"), "Marked as Sent.")}
              >
                I see it in Gmail Sent
              </button>
              <button
                type="button"
                className="btn sm secondary"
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
                  className="btn ghost sm"
                  style={{ marginLeft: 6 }}
                  onClick={() => onPreviewResume(selectedResume.preview_url)}
                >
                  Preview PDF
                </button>
              )}
            </label>
            <select value={resumeId} onChange={(e) => setResumeId(e.target.value)} disabled={locked}>
              <option value="">No attachment</option>
              {resumes.map((r) => (
                <option key={r.id} value={r.id}>{r.filename}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label>Email Tone</label>
            <select value={tone} onChange={(e) => setTone(e.target.value)} disabled={locked}>
              {(usage?.allowed_tones || ["formal"]).map((t) => (
                <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>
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
              type="button"
              className="btn secondary"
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
              type="button"
              className="btn secondary"
              disabled={busy}
              onClick={() => runAction(() => api.redraft(job.id, { resume_id: resumeId || null, tone }), "Email regenerated.")}
            >
              Regenerate Email
            </button>

            <button
              type="button"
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
              type="button"
              className="btn secondary"
              disabled={busy || !gmail?.connected}
              title={!gmail?.connected ? "Connect Gmail in Integrations first" : "Sends ONLY to TEST_EMAIL_ADDRESS with no attachment"}
              onClick={() => runAction(() => api.testSend(job.id), "Test email sent to TEST_EMAIL_ADDRESS.")}
            >
              Test Send
            </button>

            <button
              type="button"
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
                type="button"
                className="btn secondary"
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
