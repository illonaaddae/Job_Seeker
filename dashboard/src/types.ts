export type JobStatus =
  | "new"
  | "scored"
  | "shortlisted"
  | "drafted"
  | "applied"
  | "rejected_by_me"
  | "expired";

export type ApplicationStatus =
  | "draft"
  | "approved"
  | "sent"
  | "failed"
  | "replied"
  | "interview"
  | "offer"
  | "rejected"
  | "ghosted"
  | "withdrawn";

export type FormState = "" | "questions" | "needs_you" | "submitting" | "unclear" | "submitted";

export interface ScoreBreakdown {
  score?: number;
  signals?: Record<string, number>;
  reasons?: string[];
  blockers?: string[];
  matched_skills?: string[];
  missing_skills?: string[];
  required_years?: number | null;
}

export interface Application {
  id: number;
  job_id: number;
  company_id: number | null;
  contact_id: number | null;
  channel: "email" | "portal" | "referral";
  status: ApplicationStatus;
  recipient_email: string;
  subject: string;
  body: string;
  cover_letter_path: string;
  cv_path: string;
  tailored_summary: string;
  generator: string;
  sent_at: string;
  notes: string;
  form_state: FormState;
  form_note: string;
  /** When submit was last pressed, or "". It may have arrived since then. */
  pressed_at: string;
  /** JSON list of what was typed into the company's form. */
  form_receipt: string;
  /** Path of the picture taken before submitting, or "". */
  form_shot: string;
  created_at: string;
  updated_at: string;
  job?: Job | null;
}

export interface Job {
  id: number;
  title: string;
  company_name: string;
  source: string;
  external_id: string;
  url: string;
  location: string;
  remote: number;
  employment_type: string;
  department: string;
  /** Only on the single job endpoint; lists leave it out. */
  description?: string;
  salary: string;
  posted_at: string;
  company_id: number | null;
  score: number;
  score_breakdown: ScoreBreakdown;
  status: JobStatus;
  discovered_at: string;
  application?: Application | null;
}

export interface Contact {
  id: number;
  company_id: number;
  email: string;
  name: string;
  title: string;
  linkedin: string;
  source: string;
  confidence: number;
  verified: number;
}

export interface Stats {
  jobs_total: number;
  companies_total: number;
  contacts_total: number;
  jobs_by_status: Record<string, number>;
  applications_by_status: Record<string, number>;
  sent: number;
  replied: number;
  positive: number;
  reply_rate: number;
  interview_rate: number;
  avg_score: number;
  followups_pending: number;
  sends_by_day: { day: string; n: number }[];
  send_enabled: boolean;
  writer: string;
  daily_cap: number;
  sent_today: number;
  next_followup: string | null;
}

export interface Reply {
  id: number;
  application_id: number | null;
  from_addr: string;
  subject: string;
  snippet: string;
  classification: string;
  received_at: string;
  draft_subject: string;
  draft_body: string;
  draft_status: "none" | "draft" | "sending" | "unclear" | "sent" | "done" | "";
  responded_at: string;
  job_id: number | null;
  company_name: string;
  title: string;
}

/** An application as the first screen lists it. */
export interface TodayRow {
  id: number;
  job_id: number;
  status: ApplicationStatus;
  channel: "email" | "portal" | "referral";
  form_state: FormState;
  form_note: string;
  pressed_at: string;
  sent_at: string;
  notes: string;
  updated_at: string;
  title: string;
  company_name: string;
  location: string;
  score: number;
}

export interface OpenQuestion {
  id: number;
  label: string;
  kind: string;
  options: string[];
  reusable: boolean;
  for: { company: string; title: string; job_id: number }[];
}

export interface KeptAnswer {
  id: number;
  key: string;
  label: string;
  kind: string;
  options: string[];
  answer: string;
  answered_at: string;
}

export interface LongAnswer {
  key: string;
  question: string;
  answer: string;
}

export interface AutopilotRules {
  paused: boolean;
  apply_online: boolean;
  /** 0 means a person approves every application. */
  auto_approve_score: number;
  daily_limit: number;
  accept_privacy: boolean;
}

export interface Autopilot {
  rules: AutopilotRules;
  /** Why forms cannot be submitted right now, or "". */
  blocked_by: string;
  email_live: boolean;
  limits: { daily_max: number; score_min: number };
  cooldown_days: number;
  /** `on` is the switch on the AI credit page, `service` is what would write now. */
  ai: { on: boolean; service: string | null; model: string; used: number; limit: number };
  schedule: { installed: boolean; supported: boolean; at?: string; weekends?: boolean };
  last_run: {
    at: string;
    live: boolean;
    found?: number;
    fits?: number;
    written?: number;
    applied?: number;
  } | null;
  sent_today: number;
  /** Undecided matches, counted in bands of five. */
  matches: { score: number; count: number }[];
}

/** Amounts are in dollars. */
export interface Credit {
  on: boolean;
  left: number;
  keep: number;
  spent_today: number;
  spent_month: number;
  per_application: number;
  /** Whether that comes from real spending yet. */
  counted: boolean;
  applications_left: number;
  /** The service with a key, or "". */
  service: string;
  model: string;
  /** Whether that model's price is known. Without one there is no limit to keep. */
  priced: boolean;
  working: boolean;
  blocked: boolean;
  calls_today: number;
  calls_limit: number;
}

export interface Today {
  questions: OpenQuestion[];
  forms: TodayRow[];
  drafts: TodayRow[];
  drafts_total: number;
  /** How many there are in all. The lists beside them are capped. */
  forms_total: number;
  replies_total: number;
  sent_total: number;
  replies: Reply[];
  sent: TodayRow[];
  queued: number;
  week: { day: string; n: number }[];
  autopilot: Autopilot;
}

export interface ReadinessCheck {
  key: string;
  label: string;
  ready: boolean;
  unlocks: string;
  how: string;
}

export interface Profile {
  identity: Record<string, string>;
  readiness?: ReadinessCheck[];
  targeting: Record<string, unknown>;
  skills: { core: string[]; secondary: string[] };
  settings: {
    daily_cap: number;
    min_score_to_draft: number;
    min_score_to_send: number;
    send_enabled: boolean;
    writer: string;
  };
}

export interface ApplyField {
  label: string;
  value: string;
  group: "you" | "links" | "logistics" | "writing";
}

export interface ApplyDocument {
  label: string;
  filename: string;
  url: string;
}

export interface FormAnswer {
  key: string;
  question: string;
  asked_as: string[];
  answer: string;
  words: number;
  source: "yours" | "tailored";
}

export interface ApplyPack {
  job: Job;
  application: Application | null;
  fields: ApplyField[];
  documents: ApplyDocument[];
  answers: FormAnswer[];
}

export interface SessionState {
  authenticated: boolean;
  auth_required: boolean;
  password_set: boolean;
}

export interface TaskStatus {
  stage: string | null;
  status: "idle" | "running" | "finished" | "failed";
  started_at?: string;
  finished_at?: string;
  result?: StageResult | null;
  error?: string;
}

export interface StageResult {
  stage: string;
  counts: Record<string, number>;
  messages: string[];
  items: Record<string, unknown>[];
}
