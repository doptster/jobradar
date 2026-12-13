// Typed client for the JobRadar API. Server components and server actions call it.
export const API_URL = process.env.JOBRADAR_API_URL ?? "http://localhost:8000";

/** Calls the API from the server. With JOBRADAR_PASSWORD set, it sends the password in a
 *  header; the variable isn't NEXT_PUBLIC_, so it never reaches the browser. */
export function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const pw = process.env.JOBRADAR_PASSWORD;
  if (pw) headers.set("x-jobradar-key", encodeURIComponent(pw));
  return fetch(`${API_URL}${path}`, { ...init, headers });
}

export type SalaryRange = {
  currency: string;
  min: number | null;
  max: number | null;
  p50: number | null;
  source: "listed" | "estimated";
  confidence: "low" | "medium" | "high";
  local_currency: string | null;
  local_min: number | null;
  local_max: number | null;
  /** Estimated as this country's pay × derived_ratio (a market with too little data). */
  derived_from?: string | null;
  derived_ratio?: number | null;
};

export type Fit = { score: number; components: Record<string, number>; reasons: string[]; impl: string; chance: number | null; matched: string[]; gaps: string[]; role: RoleMatch | null; specialty: string | null; hidden: string | null; work_auth: WorkAuth | null; dealbreakers?: Dealbreaker[] };
export type WorkAuth = { flag: string; label: string; quote: string };

export type Status =
  | "saved" | "applying" | "applied" | "screening" | "interviewing"
  | "offer" | "accepted" | "rejected" | "ghosted" | "withdrawn";

export type Urgency = { reposts: number; open_weeks: number; label: string };

export type Job = {
  fingerprint: string;
  urgency?: Urgency | null;
  ghost?: Ghost | null;
  reposts?: number;
  title: string;
  company: string;
  url: string;
  country: string;
  city: string | null;
  location: string | null;
  work_mode: string;
  level: string;
  track: string;
  description: string;
  skills: string[];
  salary: SalaryRange | null;
  salary_estimate: SalaryRange | null;
  sources: string[];
  posted_at: string | null;
  first_seen: string;
  active: boolean;
  closed_at?: string | null;
  prev_salary?: SalaryRange | null;
  salary_changed_at?: string | null;
  fit: Fit | null;
  application_id: string | null;
  application_status: Status | null;
};

export type Ghost = { label: string; reasons: string[] };
export type JobPage = { items: Job[]; total: number; hidden: number };

export type Application = {
  id: string;
  job_fingerprint: string;
  status: Status;
  notes: string;
  created_at: string;
  history: { from_status: Status | null; to_status: Status; at: string; note: string | null }[];
  allowed: Status[];
  job: { fingerprint: string; title: string; company: string; country: string; city: string | null; url: string; fit: number | null } | null;
  contacts: Contact[];
  log: LogEntry[];
  follow_up_on: string | null;
};

export type Contact = { name: string; role: string; email: string; phone: string; link: string };
export type LogKind = "call" | "email" | "interview" | "note";
export type LogEntry = { kind: LogKind; text: string; at: string; on: string | null; edited_at?: string | null };
export type Reminder = { application_id: string; kind: "interview" | "follow_up_due" | "no_reply" | "ghosted"; text: string; due: string; suggest_status: Status | null };

export type Board = { columns: { status: Status; items: Application[] }[] };

export type Stats = {
  active_jobs: number;
  new_this_week: number;
  by_country: Record<string, number>;
  applications: Record<string, number>;
  last_crawl: { started_at: string; finished_at: string | null; discovered: number; updated: number; errors: Record<string, string> } | null;
};

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(`${path}`, { cache: "no-store", ...init });
  if (!res.ok) throw new Error(`${path}: ${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

const k = (n: number | null) => (n == null ? "?" : `${Math.round(n / 1000)}k`);

/** Salary in the job's own currency first (e.g. SGD for SG), your currency after it. */
export function salaryOf(job: Pick<Job, "salary" | "salary_estimate">) {
  const s = job.salary ?? job.salary_estimate;
  if (!s || (s.min == null && s.max == null)) return null;
  const mine = `${s.currency} ${k(s.min)}–${k(s.max)}/mo`;
  const local = s.local_currency && s.local_currency !== s.currency && (s.local_min != null || s.local_max != null)
    ? `${s.local_currency} ${k(s.local_min)}–${k(s.local_max)}/mo` : null;
  return {
    text: local ?? mine,
    converted: local ? `≈ ${mine}` : null,
    estimated: s.source === "estimated",
    confidence: s.confidence,
    derived: s.derived_from && s.derived_ratio != null ? { from: s.derived_from, ratio: s.derived_ratio } : null,
  };
}

export const chancePct = (f: Fit | null | undefined) => (f?.chance == null ? null : Math.round(f.chance * 100));

export type TopPick = { job: Job; why: string };
export type SalaryData = { enabled: boolean; countries: Record<string, { rows: number; from_you: number; needed: number; estimates_on: boolean; low_confidence_below: number; derived?: { from: string; ratio: number; fitted_on: number } | null }> };
export type SalaryPoint = { id: string; title: string; country: string; min: number | null; max: number | null; currency: string; period: "monthly" | "annual"; note: string; added_at: string };
export type Company = {
  key: string; name: string; countries: string[]; open_jobs: string[]; closed: number;
  weekly: { week: string; new: number }[]; visa: { label: string; jobs: number; quote: string }[]; visa_of: number; hard_to_fill: number;
  domains: string[]; watched: boolean;
  recruiter_posts: { fingerprint: string; title: string; company: string; score: number; reasons: string[] }[];
  jobs: Job[]; applications: { id: string; fingerprint: string; title: string; status: Status }[];
};
export const companyHref = (name: string) => `/companies/${encodeURIComponent(name)}`;
export type JobRef = { fingerprint: string; title: string; company: string };
export type WhatsNew = {
  since: string; new_matches: number; new_strong: number; new_picks: TopPick[];
  closed: JobRef[]; salaries: (JobRef & { before: SalaryRange | null; after: SalaryRange | null })[];
};

export function since(iso: string | null): string {
  if (!iso) return "";
  const d = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000);
  return d <= 0 ? "today" : d === 1 ? "1 day ago" : d < 30 ? `${d} days ago` : `${Math.floor(d / 30)} mo ago`;
}

export const STATUS_LABEL: Record<Status, string> = {
  saved: "Saved", applying: "Applying", applied: "Applied", screening: "Screening",
  interviewing: "Interviewing", offer: "Offer", accepted: "Accepted", rejected: "Rejected",
  ghosted: "Ghosted", withdrawn: "Withdrawn",
};

export type Role = { title: string; company: string; start: string; end: string; bullets: string[] };
export type Resume = {
  name: string; headline: string; contact: string[]; summary: string; skills: string[];
  experience: Role[]; education: string[]; other: Record<string, string[]>; text: string;
};
export type Suggestion = { section: string; original: string; suggested: string; reason: string; new_claims: string[] };
export type Tailoring = {
  job_fingerprint: string; suggestions: Suggestion[]; keywords_present: string[];
  keywords_missing: string[]; coverage: number; impl: string;
};
export type ApplyPack = {
  job_fingerprint: string; apply_url: string; cover_letter: string;
  answers: { question: string; answer: string; source: string; needs_review: boolean }[];
  checklist: string[];
};
export type PrepBrief = {
  band: string; loop: string; rounds: string; mix: Record<string, number>;
  focus: { label: string; why: string | null; prepare: string[] }[];
  stories: string[]; brush_up: string[];
  practice: { id: string; category: string; title: string; minutes: number; url: string }[];
};
export type CompanyReviews = {
  company: string; links: { site: string; url: string }[]; at: string | null; can_search: boolean;
  reviews: { company: string; found: boolean; overall: string; ratings: string[]; pros: string[]; cons: string[]; engineering: string; sources: { title: string; url: string }[] } | null;
};
export type CompanyAbout = {
  company: string; recruiter: boolean; at: string | null; can_search: boolean;
  known: { key: string; open_jobs: number; closed: number; countries: string[]; domains: string[]; hard_to_fill: number;
    visa: { label: string; jobs: number; quote: string }[]; visa_of: number; watched: boolean; applications: number } | null;
  about: { company: string; found: boolean; summary: string; facts: string[]; news: string[]; tech: string; sources: { title: string; url: string }[] } | null;
};
export type Diagnosis = {
  in_list: boolean; fit: number | null; hidden: string | null; apply_now: boolean;
  reasons: { code: string; text: string; fix: string | null; fix_href: string | null }[];
  board: { ats: string; board: string; jobs: number } | null;
};
export type CallPrep = {
  questions: { id: string; ask: string; why: string }[];
  anchor: { currency: string; floor: number | null; band: [number, number, number] | null; basis: string; ask_low: number | null; ask_high: number | null; script: string };
  notes: string; notes_updated: string | null; focus: string[];
};
export type LLMStatus = { configured: boolean; provider: string; model: string | null };

/** GET that resolves to null on 404 instead of throwing. */
export async function maybe<T>(path: string): Promise<T | null> {
  const res = await apiFetch(`${path}`, { cache: "no-store" });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json() as Promise<T>;
}

export type MarketReport = {
  total_active: number;
  by_country: Record<string, number>;
  by_level: Record<string, number>;
  by_track: Record<string, number>;
  weekly: { week: string; counts: Record<string, number> }[];
  skills: { skill: string; recent: number; previous: number; change: number }[];
  salary_bands: { key: string; n: number; p25: number; p50: number; p75: number; currency: string }[];
  companies: { company: string; new_postings: number; active: number }[];
};
export type Segment = { key: string; applied: number; responded: number; rate: number };
export type PersonalReport = {
  funnel: Record<string, number>;
  response_rate: number | null;
  by_level: Segment[];
  by_track: Segment[];
  by_source: Segment[];
  median_days_to_response: number | null;
  stale: { application_id: string; title: string; company: string; days_since_applied: number }[];
  what_gets_replies?: ReplyDimension[];
};
export type ReplyGroup = { key: string; applied: number; replied: number; interviewed: number; reply_rate: number; interview_rate: number };
export type ReplyDimension = { key: string; label: string; groups: ReplyGroup[]; comparable: boolean; note: string };

export type Region = { country: string; cities: string[]; remote: boolean };
export type Prefs = {
  profile: { name: string | null; current_title: string | null; current_level: string; years_experience: number | null; skills: string[]; resume_pdf?: string | null };
  search: {
    titles: string[]; expand_titles: boolean; levels: string[]; regions: Region[];
    salary: { currency: string; min_monthly: number | null; min_currency: string | null; max_monthly: number | null; include_estimated: boolean; include_unknown: boolean; by_country?: Record<string, { min_monthly: number | null; currency: string | null }> };
    posted_within_days: number; must_have: string[]; nice_to_have: string[];
    exclude_companies: string[]; exclude_keywords: string[];
    top_picks: { min_fit: number; max_age_days: number; limit: number; require_salary: boolean };
    skip_titles: string[];
  };
  sources: Record<string, { enabled: boolean; boards?: string[]; names?: Record<string, string>; [k: string]: unknown }>;
  schedule: { crawl_cron: string; timezone: string };
  email: { enabled: boolean; host: string; username: string; password_env: string; folder: string; since_days: number; use_llm: boolean; job_mail_only?: boolean };
  fit_weights: Record<string, number> | null;
  tuning: Tuning;
  notify: NotifyPrefs;
};
export type NotifyPrefs = { enabled: boolean; channel: "email" | "telegram"; email_to: string; smtp_host: string; smtp_port: number; telegram_chat_id: string; telegram_token_env: string };
export type OutreachKind = "referral" | "hiring_manager" | "recruiter_reply" | "follow_up" | "thank_you";
export type OutreachKindInfo = { kind: OutreachKind; label: string; when: string };
export type OutreachDraft = { kind: OutreachKind; label: string; subject: string; body: string; source: "llm" | "template"; warnings: string[]; impl: string };
export type Offer = { id: string; label: string; application_id: string | null; country: "MY" | "SG"; currency: string; base_monthly: number; months_per_year: number; bonus_pct: number; equity_per_year: number; allowances_monthly: number; on_ep: boolean; no_retirement: boolean; costs_monthly: number; notes: string };
export type TakeHome = { offer_id: string; currency: string; gross: number; retirement: number; social: number; tax: number; net: number; costs: number; left: number; lines: { label: string; year: number }[]; notes: string[]; effective_tax_rate: number };
export type OfferRow = { offer: Offer; result: TakeHome; gross: number; net: number; left: number; net_monthly: number; left_monthly: number };
export type Comparison = { currency: string; rows: OfferRow[]; notes: string[]; sources: Record<string, { title: string; url: string }[]>; years: Record<string, string> };
export type OffersOut = { offers: Offer[]; comparison: Comparison };
export type DigestPreview = { since: string; last_sent: string | null; subject: string; text: string; html: string; empty: boolean; secret_set: boolean; secret_env: string };
export type Choice = "want" | "ok" | "hide";
export type VisaChoice = "ignore" | "ok" | "hide";
export type Tuning = { specialties: Record<string, Choice>; ok_penalty: number; boost_keywords: string[]; boost_points: number; needs_visa_for: string[]; work_auth: Record<string, VisaChoice>; dealbreakers?: Record<string, DealChoice>; dealbreaker_penalty?: number; learn?: boolean };
export type DealChoice = "ignore" | "lower" | "hide";
export type Dealbreaker = { key: string; label: string; quote: string };
export type FeedbackSummary = {
  reasons: Record<string, string>; counts: Record<string, number>; on: boolean;
  suggestions: { id: string; text: string; count: number }[];
  learning: { liked: number; disliked: number; needed: number; active: boolean };
};
export type JobFeedback = { feedback: { reason: string; note: string; at: string } | null; hidden: string | null };
export type TuningOut = {
  tuning: Tuning; exclude_keywords: string[]; unclear_jobs: number; expand_titles: boolean; hidden: number;
  specialties: { key: string; label: string; choice: Choice; default: Choice; jobs: number; yours: boolean; evidence: string | null }[];
  titles: { title: string; skipped: boolean }[];
  work_auth: { flag: string; label: string; choice: VisaChoice; jobs: number; example: string | null }[];
  needs_visa_for: string[]; work_auth_countries: string[];
  dealbreakers: { key: string; label: string; choice: DealChoice; jobs: number; example: string | null }[];
};
export type TuningPreview = {
  top: { fingerprint: string; title: string; company: string; specialty: string | null; before: number | null; after: number; before_rank: number | null; rank: number; why: string | null }[];
  hidden: number; newly_hidden: string[]; lowered: number; boosted: number; total: number;
};
export type PrefsOut = { onboarded: boolean; preferences: Prefs };
export type Suggestions = {
  name: string | null; current_title: string | null; current_level: string; years_experience: number | null;
  skills: string[]; titles: string[]; selected: string[]; levels: string[];
};
export type KnownBoards = Record<string, Record<string, string>>;
export type Employer = { name: string; ats: string; board: string; countries: string[]; group: string; open: number | null; watched: boolean };
export type SimilarCompany = { key: string; name: string; score: number; reasons: string[]; open_jobs: number; countries: string[] };
export type TitleSuggestion = { title: string; count: number; companies: string[] };
export type StarterList = { checked: string; groups: Record<string, string>; employers: Employer[] };

export type InboxItem = {
  id: number; received_at: string; sender: string; subject: string; kind: string;
  company: string | null; role: string | null; application_id: string | null;
  proposed_status: Status | null; reason: string | null; confidence: number;
};
export type EmailStatus = { enabled: boolean; configured: boolean; username: string; last_sync: string | null; pending: number };

export type PrepSession = { day: string; category: string; title: string; minutes: number; url: string | null; item_id: string | null; done: boolean; rating: number | null };
export type PrepPlan = { application_id: string | null; title: string; interview_date: string; band: string; sessions: PrepSession[] };
export type PrepOverview = { application_id: string; title: string; company: string; status: Status; has_plan: boolean; interview_date: string | null; done: number; total: number };
export type RoutineSlot = { weekday: number; category: string; minutes: number };
export type Routine = { slots: RoutineSlot[]; week_start: string; sessions: PrepSession[]; focus: string[] };
export type MockQuestion = { question: string; category: string; proves: string; gap: boolean; jd_line: string | null; resume_line?: string | null };
export type FollowUp = { question: string; answer: string };
export type MockGrade = { answer: string; score: number; worked: string[]; missing: string[]; stronger: string | null; note: string | null; at: string; by?: string | null; follow_ups?: FollowUp[] };
export type DesignStage = { key: string; name: string; minutes: number; ask: string; covers: string[] };
export type StageGrade = { answer: string; score: number; worked: string[]; missing: string[]; follow_ups: FollowUp[]; at: string; minutes: number | null };
export type DesignRound = { id: string; title: string; prompt: string; created_at: string; stages: DesignStage[]; outline: string[]; grades: Record<string, StageGrade> };
export type DesignSummary = { title: string; graded: number; of: number; average: number | null; weakest: string[]; over_time: string[] };
export type DesignOut = { round: DesignRound; summary: DesignSummary };
export type MockSession = { id: string; application_id: string; created_at: string; questions: MockQuestion[]; grades: Record<string, MockGrade> };
export type BankItem = { id: string; category: string; title: string; levels: string[]; minutes: number; url: string };
export type QA = { category: string; question: string; why_asked: string; model_answer: string; source: string };
export type Dossier = { company: string; summary: string; talking_points: string[]; sources: { title: string; url: string }[]; grounded: boolean };

export type TitleFit = {
  title: string; alt_titles: string[]; level: string; track: string; score: number;
  reasons: string[]; gaps: string[]; note: string | null; open_jobs: number | null; impl: string;
};

export type RoleMatch = {
  score: number; parts: Record<string, number>;
  demands: { signal: string; label: string; jd_line: string; resume_line: string | null }[];
  jd_mgmt: number; resume_mgmt: number; jd_domains: string[]; resume_domains: string[];
  reasons: string[]; gaps: string[]; impl: string;
};
export type DeepCompare = {
  summary: string; overall: "strong" | "good" | "stretch" | "weak";
  requirements: { requirement: string; verdict: "strong" | "partial" | "missing"; evidence: string; advice: string }[];
};

export type BoardSuggestion = { key: string; company: string; ats: string; board: string; jobs: number; seen: number };
export type CodingTest = { args: unknown[] | null; ctor: unknown[] | null; ops: unknown[][] | null; expected: unknown };
export type CodingProblem = { id: string; title: string; kind: "function" | "class"; name: string; statement: string; starter: string; tests: CodingTest[]; hints: string[] };
export type CodingAttempt = { code: string; passed: number; total: number; minutes: number | null; at: string };
export type CodingGrade = { score: number; worked: string[]; missing: string[]; follow_ups: FollowUp[]; at: string };
export type CodingRound = { id: string; application_id: string; created_at: string; problems: CodingProblem[]; minutes: number; attempts: Record<string, CodingAttempt>; grades: Record<string, CodingGrade> };
