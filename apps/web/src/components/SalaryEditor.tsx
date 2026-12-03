"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { setManualSalary } from "@/lib/actions";
import type { Job } from "@/lib/api";
import { input } from "./PrefsEditor";

/** For jobs you added yourself: add the salary later (e.g. after the recruiter call). */
export function SalaryEditor({ job }: { job: Job }) {
  const router = useRouter();
  const s = job.salary;
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({
    min: s?.local_min != null ? String(Math.round(s.local_min)) : s?.min != null ? String(Math.round(s.min)) : "",
    max: s?.local_max != null ? String(Math.round(s.local_max)) : s?.max != null ? String(Math.round(s.max)) : "",
    cur: s?.local_currency ?? s?.currency ?? (job.country === "SG" ? "SGD" : "MYR"),
  });
  const [err, setErr] = useState<string | null>(null);
  const [busy, start] = useTransition();
  const num = (v: string) => (v.replace(/\D/g, "") === "" ? null : Number(v.replace(/\D/g, "")));
  const save = (clear = false) => start(async () => {
    const r = await setManualSalary(job.fingerprint, clear
      ? { salary_min: null, salary_max: null, salary_currency: null }
      : { salary_min: num(f.min), salary_max: num(f.max), salary_currency: f.cur });
    if (r.error) { setErr(r.error); return; }
    setErr(null); setOpen(false); router.refresh();
  });

  if (!open) {
    return <button type="button" onClick={() => setOpen(true)} className="ml-2 text-sm text-accent hover:underline">{s ? "Edit salary" : "Add salary"}</button>;
  }
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 rounded-md border border-border bg-surface p-2 text-sm">
      <span className="text-fg-muted">Per month</span>
      <input inputMode="numeric" className={`${input} w-28`} value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} placeholder="from" aria-label="Salary from" />
      <span>–</span>
      <input inputMode="numeric" className={`${input} w-28`} value={f.max} onChange={(e) => setF({ ...f, max: e.target.value })} placeholder="to" aria-label="Salary to" />
      <select className={input} value={f.cur} onChange={(e) => setF({ ...f, cur: e.target.value })} aria-label="Salary currency">{["SGD", "MYR", "USD"].map((c) => <option key={c}>{c}</option>)}</select>
      <button type="button" onClick={() => save()} disabled={busy || (num(f.min) == null && num(f.max) == null)} className="rounded-md bg-accent px-3 py-1.5 font-medium text-white disabled:opacity-60">Save</button>
      {s && <button type="button" onClick={() => save(true)} disabled={busy} className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2">Clear</button>}
      <button type="button" onClick={() => setOpen(false)} className="px-2 text-fg-muted hover:text-fg">Cancel</button>
      {err && <span className="w-full text-red-500">{err}</span>}
    </div>
  );
}
