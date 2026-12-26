import type {
  Application,
  ApplyPack,
  Autopilot,
  AutopilotRules,
  Contact,
  Credit,
  Job,
  KeptAnswer,
  LongAnswer,
  OpenQuestion,
  Profile,
  Reply,
  SessionState,
  Stats,
  TaskStatus,
  Today,
} from "./types";

const TOKEN_KEY = "jobseeker.token";

export function getToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setToken(value: string): void {
  try {
    if (value) localStorage.setItem(TOKEN_KEY, value);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* private browsing, nothing to do */
  }
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init.headers ?? {}),
    },
  });

  if (response.status === 401) {
    // The session expired or was never established. The server renders the
    // login screen for any page request, so a reload is the whole flow.
    window.location.reload();
    throw new ApiError("sign in required", 401);
  }

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const payload = (await response.json()) as { error?: string };
      if (payload.error) detail = payload.error;
    } catch {
      /* the body was not JSON, keep the status text */
    }
    throw new ApiError(detail, response.status);
  }
  return (await response.json()) as T;
}

function post<T>(path: string, body: unknown = {}): Promise<T> {
  return request<T>(path, { method: "POST", body: JSON.stringify(body) });
}

export interface JobQuery {
  status?: string;
  min_score?: number;
  source?: string;
  search?: string;
  limit?: number;
  offset?: number;
}

export const api = {
  stats: () => request<Stats>("/api/stats"),
  session: () => request<SessionState>("/auth/session"),
  applyPack: (jobId: number) => request<ApplyPack>(`/api/jobs/${jobId}/apply-pack`),
  rebuildAnswers: (jobId: number) =>
    post<{ answers: ApplyPack["answers"] }>(`/api/jobs/${jobId}/answers`, {}),

  changePassword: (currentPassword: string, newPassword: string) =>
    post<{ ok: boolean }>("/auth/password", {
      current_password: currentPassword,
      new_password: newPassword,
    }),

  signOut: async () => {
    await fetch("/auth/logout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    window.location.reload();
  },

  profile: () => request<Profile>("/api/profile"),

  jobs: (query: JobQuery = {}) => {
    const params = new URLSearchParams();
    Object.entries(query).forEach(([key, value]) => {
      if (value !== undefined && value !== "" && value !== null) {
        params.set(key, String(value));
      }
    });
    const suffix = params.toString();
    return request<{ jobs: Job[]; total: number }>(`/api/jobs${suffix ? `?${suffix}` : ""}`);
  },

  job: (id: number) =>
    request<{
      job: Job;
      application: Application | null;
      company: Record<string, unknown> | null;
      contacts: Contact[];
    }>(`/api/jobs/${id}`),

  applications: (query: { status: string; search: string; limit: number; offset: number }) =>
    request<{ applications: Application[]; counts: Record<string, number>; total: number }>(
      `/api/applications?${new URLSearchParams(
        Object.entries(query)
          .filter(([, value]) => value !== "")
          .map(([key, value]) => [key, String(value)]),
      )}`,
    ),

  today: () => request<Today>("/api/today"),
  setAutopilot: (changes: Partial<AutopilotRules>) => post<Autopilot>("/api/autopilot", changes),

  credit: () => request<Credit>("/api/credit"),
  setCredit: (changes: Partial<Pick<Credit, "on" | "left" | "keep">>) =>
    post<Credit>("/api/credit", changes),

  questions: () => request<{ open: OpenQuestion[]; kept: KeptAnswer[] }>("/api/questions"),
  answerQuestion: (id: number, answer: string, reuse: boolean) =>
    post<{ released: number; answer: string }>(`/api/questions/${id}`, { answer, reuse }),
  forgetAnswer: (key: string) => post("/api/questions/forget", { key }),
  longAnswers: () => request<{ answers: LongAnswer[] }>("/api/answers"),
  saveLongAnswer: (key: string, answer: string) => post("/api/answers", { key, answer }),

  formAction: (
    applicationId: number,
    action: "retry" | "submitted" | "skip" | "finish",
    notReceived = false,
  ) =>
    post(`/api/applications/${applicationId}/form`, {
      action,
      ...(notReceived ? { not_received: true } : {}),
    }),
  sendReply: (id: number, body: string, notSent = false) =>
    post(`/api/replies/${id}`, { action: "send", body, ...(notSent ? { not_sent: true } : {}) }),
  closeReply: (id: number) => post(`/api/replies/${id}`, { action: "done" }),

  replies: () => request<{ replies: Reply[] }>("/api/replies"),

  draftJob: (id: number, writer?: string) =>
    post<{ application: Application }>(`/api/jobs/${id}/draft`, { writer }),
  setJobStatus: (id: number, status: string) => post(`/api/jobs/${id}/status`, { status }),
  approve: (applicationId: number) => post(`/api/applications/${applicationId}/approve`),
  setApplicationStatus: (applicationId: number, status: string) =>
    post(`/api/applications/${applicationId}/status`, { status }),
  importUrl: (url: string) => post<{ job: Job }>("/api/jobs/import", { url }),

  // Starting a stage returns as soon as the work begins. A discover run takes
  // minutes and hosts cut long requests off, so the outcome is polled.
  run: (stage: string, body: Record<string, unknown> = {}) =>
    post<{ stage: string; status: string }>(`/api/run/${stage}`, body),

  runStatus: () => request<TaskStatus>("/api/run/status"),
};
