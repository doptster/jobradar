// Typed client for the JobRadar API. Server components call it directly.
export const API_URL = process.env.JOBRADAR_API_URL ?? "http://localhost:8000";

export type SalaryRange = {
  currency: string;
  min: number | null;
  max: number | null;
  p50: number | null;
  source: "listed" | "estimated";
  confidence: "low" | "medium" | "high";
};

export type Job = {
  fingerprint: string;
  title: string;
  company: string;
  url: string;
  country: string;
  city: string | null;
  work_mode: string;
  level: string;
  track: string;
  skills: string[];
  salary: SalaryRange | null;
  salary_estimate: SalaryRange | null;
  sources: string[];
  first_seen: string;
  active: boolean;
};

export type JobPage = { items: Job[]; total: number };

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init });
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json() as Promise<T>;
}

export function formatSalary(job: Job): { text: string; estimated: boolean } | null {
  const s = job.salary ?? job.salary_estimate;
  if (!s || (s.min == null && s.max == null)) return null;
  const k = (n: number | null) => (n == null ? "?" : `${Math.round(n / 1000)}k`);
  const text = `${s.currency} ${k(s.min)}–${k(s.max)}/mo`;
  return { text, estimated: s.source === "estimated" };
}
