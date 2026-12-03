"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { addManual, parseManual } from "@/lib/actions";
import { input } from "./PrefsEditor";

const label = "block text-sm";

export type ManualInitial = { url?: string; title?: string; company?: string; location?: string; country?: string; description?: string };

export function ManualJobForm({ initial, note }: { initial?: ManualInitial; note?: string } = {}) {
  const router = useRouter();
  const [f, setF] = useState({ url: "", title: "", company: "", location: "", country: "", description: "", salary_min: "", salary_max: "", salary_currency: "SGD", ...initial });
  const [msg, setMsg] = useState<string | null>(note ?? null);
  const [busy, start] = useTransition();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  const fill = () => start(async () => {
    if (f.description.trim().length < 40) { setMsg("Paste the job description first."); return; }
    const r = await parseManual(f.description);
    if ("error" in r) { setMsg(r.error); return; }
    setF((d) => ({ ...d, title: d.title || r.title, company: d.company || r.company, location: d.location || r.location, country: d.country || (r.country ?? "") }));
    setMsg("Filled in what I could find. Check it before saving.");
  });

  const save = () => start(async () => {
    const num = (v: string) => (v.trim() === "" ? null : Number(v.replace(/[^\d.]/g, "")));
    const r = await addManual({
      ...f, country: f.country || null, salary_min: num(f.salary_min), salary_max: num(f.salary_max),
      salary_currency: f.salary_min || f.salary_max ? f.salary_currency : null,
    });
    if (r.error) setMsg(r.error); else router.push(`/jobs/${r.fingerprint}`);
  });

  return (
    <div className="space-y-4 rounded-lg border border-border bg-surface p-4">
      <label className={label}>Job description <span className="text-fg-muted">(paste the whole post)</span>
        <textarea className={`${input} mt-1 block h-56 w-full`} value={f.description} onChange={set("description")} placeholder="About the job…" />
      </label>
      <button type="button" onClick={fill} disabled={busy} className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2 disabled:opacity-60">Fill in from the text</button>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className={label}>Job title<input className={`${input} mt-1 block w-full`} value={f.title} onChange={set("title")} placeholder="Head of Engineering" /></label>
        <label className={label}>Company<input className={`${input} mt-1 block w-full`} value={f.company} onChange={set("company")} placeholder="Leave empty if a recruiter doesn't name it" /></label>
        <label className={label}>Location<input className={`${input} mt-1 block w-full`} value={f.location} onChange={set("location")} placeholder="Kuala Lumpur, Malaysia" /></label>
        <label className={label}>Country
          <select className={`${input} mt-1 block w-full`} value={f.country} onChange={set("country")}>
            <option value="">Work it out from the location</option><option value="MY">Malaysia</option><option value="SG">Singapore</option><option value="OTHER">Elsewhere</option>
          </select>
        </label>
        <label className={`${label} sm:col-span-2`}>Link <span className="text-fg-muted">(optional)</span><input className={`${input} mt-1 block w-full`} value={f.url} onChange={set("url")} placeholder="https://www.linkedin.com/jobs/view/…" /></label>
      </div>
      <fieldset className="text-sm">
        <legend>Salary per month <span className="text-fg-muted">(optional, if the post says)</span></legend>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <input inputMode="numeric" className={`${input} w-32`} value={f.salary_min} onChange={set("salary_min")} placeholder="from" aria-label="Salary from" />
          <span>–</span>
          <input inputMode="numeric" className={`${input} w-32`} value={f.salary_max} onChange={set("salary_max")} placeholder="to" aria-label="Salary to" />
          <select className={input} value={f.salary_currency} onChange={set("salary_currency")} aria-label="Salary currency">{["SGD", "MYR", "USD"].map((c) => <option key={c}>{c}</option>)}</select>
        </div>
      </fieldset>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={save} disabled={busy} className="rounded-md bg-accent px-4 py-2 font-medium text-white disabled:opacity-60">{busy ? "Working…" : "Add and score it"}</button>
        {msg && <span className="text-sm text-fg-muted">{msg}</span>}
      </div>
    </div>
  );
}
