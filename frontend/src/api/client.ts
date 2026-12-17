const TOKEN_KEY = "civiclens_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (typeof err.detail === "string") {
        msg = err.detail;
      } else if (Array.isArray(err.detail)) {
        msg = err.detail
          .map((d: any) => d?.msg || JSON.stringify(d))
          .filter(Boolean)
          .join("; ");
      }
    } catch {
      // ignore
    }
    throw new ApiError(res.status, msg);
  }
  return res.json();
}

export const api = {
  getHealth: () =>
    apiFetch<{ status: string; db_backend?: string; storage_backend?: string; ai_mode?: string }>("/api/health"),

  registerCitizen: (body: {
    full_name: string;
    mobile_number: string;
    email?: string;
    password: string;
    preferred_language: string;
  }) => apiFetch<{ access_token: string; user: any }>("/api/auth/register", { method: "POST", body: JSON.stringify(body) }),

  loginCitizen: (identifier: string, password: string) =>
    apiFetch<{ access_token: string; user: any; is_demo?: boolean }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ identifier, password }),
    }),

  loginInspector: (identifier: string, password: string) =>
    apiFetch<{ access_token: string; user: any }>("/api/auth/inspector/login", {
      method: "POST",
      body: JSON.stringify({ identifier, password }),
    }),

  startDemo: (lang: string) =>
    apiFetch<{ access_token: string; user: any; is_demo: boolean }>(`/api/auth/demo?preferred_language=${lang}`, {
      method: "POST",
    }),

  getMe: () => apiFetch<any>("/api/auth/me"),

  updateLanguage: (preferred_language: string) =>
    apiFetch<any>("/api/auth/me/language", {
      method: "PATCH",
      body: JSON.stringify({ preferred_language }),
    }),

  submitComplaint: (formData: FormData) =>
    apiFetch<any>("/api/complaints", { method: "POST", body: formData }),

  getMyComplaints: () => apiFetch<{ items: any[] }>("/api/complaints/my"),

  getPublicMap: () => apiFetch<{ items: any[]; road_regions: any[] }>("/api/complaints/public-map"),

  submitFeedback: (complaintId: string, formData: FormData) =>
    apiFetch<any>(`/api/complaints/${complaintId}/feedback`, { method: "POST", body: formData }),

  getInbox: () => apiFetch<{ items: any[]; unread_count: number }>("/api/inbox"),

  markRead: (notifId: string) => apiFetch<any>(`/api/inbox/${notifId}/read`, { method: "PATCH" }),

  getCivilScore: () => apiFetch<{ civil_score: number; is_demo: boolean; transactions: any[] }>("/api/civil-score"),

  // Inspector & Admin
  getInspectorOverview: () => apiFetch<any>("/api/inspector/overview"),

  assignTechnician: (complaintId: string, body: any) =>
    apiFetch<any>(`/api/inspector/complaints/${complaintId}/assign`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  resolveComplaint: (complaintId: string, formData: FormData) =>
    apiFetch<any>(`/api/inspector/complaints/${complaintId}/resolve`, {
      method: "POST",
      body: formData,
    }),

  changeStatus: (complaintId: string, new_status: string, notes = "") =>
    apiFetch<any>(`/api/inspector/complaints/${complaintId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ new_status, notes }),
    }),

  updateClassification: (complaintId: string, body: any) =>
    apiFetch<any>(`/api/inspector/complaints/${complaintId}/classification`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  splitDuplicate: (complaintId: string, report_id: string) =>
    apiFetch<any>(`/api/inspector/complaints/${complaintId}/split-duplicate`, {
      method: "POST",
      body: JSON.stringify({ report_id }),
    }),

  // Admin
  listInspectors: () => apiFetch<{ items: any[] }>("/api/admin/inspectors"),
  createInspector: (body: any) =>
    apiFetch<any>("/api/admin/inspectors", { method: "POST", body: JSON.stringify(body) }),
  toggleInspector: (userId: string, is_active: boolean) =>
    apiFetch<any>(`/api/admin/inspectors/${userId}`, { method: "PATCH", body: JSON.stringify({ is_active }) }),
  getConfigs: () => apiFetch<{ road_regions: any[]; sla_configs: any[] }>("/api/admin/road-regions"),
  createRoadRegion: (body: any) =>
    apiFetch<any>("/api/admin/road-regions", { method: "POST", body: JSON.stringify(body) }),
  updateRoadRegion: (regionId: string, body: any) =>
    apiFetch<any>(`/api/admin/road-regions/${regionId}`, { method: "PUT", body: JSON.stringify(body) }),
  updateSlaConfig: (body: any) =>
    apiFetch<any>("/api/admin/sla-configs", { method: "PUT", body: JSON.stringify(body) }),
  importDemoData: (body: any) =>
    apiFetch<any>("/api/admin/demo/import", { method: "POST", body: JSON.stringify(body) }),
  importDemoCsv: (body: { batch_label?: string; csv_text: string }) =>
    apiFetch<any>("/api/admin/demo/import-csv", { method: "POST", body: JSON.stringify(body) }),
  resetDemo: () => apiFetch<any>("/api/admin/demo/reset", { method: "POST" }),
  getAuditLogs: () => apiFetch<{ items: any[] }>("/api/admin/audit-logs"),
};
