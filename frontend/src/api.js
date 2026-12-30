const TOKEN_KEY = "jea_access_token";
export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setStoredToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function resolveApiUrl(path) {
  if (!path) return "";
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;
}

async function call(path, options = {}) {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const url = resolveApiUrl(`/api${path.startsWith("/") ? path : `/${path}`}`);
  let res;
  try {
    res = await fetch(url, {
      ...options,
      headers,
      credentials: "include",
    });
  } catch {
    throw new Error("Unable to reach the Apliora API right now (server may be waking up or storage returned an error). Wait 15 seconds and retry.");
  }
  if (!res.ok) {
    let detail = res.statusText || "Request failed";
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* ignore non-JSON error */
    }
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  const ctype = res.headers.get("content-type") || "";
  if (ctype.includes("application/json")) return res.json();
  return res.text();
}

export async function fetchProtectedBlobUrl(path) {
  const token = getStoredToken();
  const res = await fetch(resolveApiUrl(path), {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    credentials: "include",
  });
  if (!res.ok) throw new Error("Unable to load protected file.");
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

const jsonOpts = (method, body) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: () => call("/health"),
  ready: () => call("/ready"),
  plans: () => call("/plans"),

  // Auth
  register: (payload) => call("/auth/register", jsonOpts("POST", payload)),
  login: (payload) => call("/auth/login", jsonOpts("POST", payload)),
  logout: () => call("/auth/logout", { method: "POST" }),
  me: () => call("/auth/me"),
  requestPasswordReset: (email) => call("/auth/password-reset/request", jsonOpts("POST", { email })),
  confirmPasswordReset: (token, new_password) =>
    call("/auth/password-reset/confirm", jsonOpts("POST", { token, new_password })),

  // Profile & Resumes
  getProfile: () => call("/profile"),
  saveProfile: (profile) => call("/profile", jsonOpts("PUT", { profile })),
  listResumes: () => call("/resumes"),
  uploadResume: (file) => {
    const form = new FormData();
    form.append("file", file);
    return call("/resumes", { method: "POST", body: form });
  },
  activateResume: (id) => call(`/resumes/${id}/activate`, { method: "POST" }),
  deleteResume: (id) => call(`/resumes/${id}`, { method: "DELETE" }),

  // Model, Usage & Analytics
  model: () => call("/model"),
  usage: () => call("/usage"),
  analytics: () => call("/analytics"),

  // Screenshots & Jobs
  uploadScreenshots: (files, resumeId, tone) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    if (resumeId) form.append("resume_id", resumeId);
    if (tone) form.append("tone", tone);
    return call("/screenshots", { method: "POST", body: form });
  },
  listJobs: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== "") qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return call(`/jobs${suffix}`);
  },
  getJob: (id) => call(`/jobs/${id}`),
  updateDetails: (id, payload) => call(`/jobs/${id}/details`, jsonOpts("PUT", payload)),
  updateDraft: (id, payload) => call(`/jobs/${id}/draft`, jsonOpts("PUT", payload)),
  redraft: (id, payload) => call(`/jobs/${id}/redraft`, jsonOpts("POST", payload || {})),
  retry: (id) => call(`/jobs/${id}/retry`, { method: "POST" }),
  resolveUncertain: (id, outcome) => call(`/jobs/${id}/resolve-uncertain`, jsonOpts("POST", { outcome })),
  testSend: (id) => {
    const form = new FormData();
    form.append("approved", "true");
    return call(`/jobs/${id}/test-send`, { method: "POST", body: form });
  },
  send: (id, confirmDuplicate = false) => {
    const form = new FormData();
    form.append("approved", "true");
    form.append("confirm_duplicate", confirmDuplicate ? "true" : "false");
    return call(`/jobs/${id}/send`, { method: "POST", body: form });
  },
  exportCsv: async () => {
    const token = getStoredToken();
    const res = await fetch(resolveApiUrl("/api/jobs/export/csv"), {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      credentials: "include",
    });
    if (!res.ok) {
      let msg = "CSV export failed";
      try {
        msg = (await res.json()).detail || msg;
      } catch {
        /* ignore */
      }
      throw new Error(msg);
    }
    return res.blob();
  },

  // Gmail
  gmailStatus: () => call("/gmail/status"),
  gmailConnectUrl: () => call("/gmail/connect?mode=json"),
  gmailDisconnect: () => call("/gmail/disconnect", { method: "POST" }),

  // Billing
  billingHistory: () => call("/billing/history"),
  billingReward: () => call("/billing/reward"),
  createOrder: (plan, promo_code = "") => call("/billing/razorpay/order", jsonOpts("POST", { plan, promo_code })),
  verifyPayment: (payload) => call("/billing/razorpay/verify", jsonOpts("POST", payload)),
  reconcileBilling: () => call("/billing/reconcile", { method: "POST" }),
  cancelSubscription: () => call("/billing/cancel", { method: "POST" }),
};
