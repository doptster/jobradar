"use client";

import { useState, useTransition } from "react";
import { saveCallNotes } from "@/lib/actions";
import type { CallPrep } from "@/lib/api";
import { input } from "./PrefsEditor";

const k = (n: number) => `${Math.round(n / 100) / 10}k`;

/** "Before the recruiter call": what to ask, what to say about pay, and your notes. */
export function CallPrepPanel({ fp, prep, open }: { fp: string; prep: CallPrep; open: boolean }) {
  const [notes, setNotes] = useState(prep.notes);
  const [saved, setSaved] = useState<string | null>(prep.notes_updated);
  const [busy, start] = useTransition();
  const a = prep.anchor;
  const save = () => start(async () => { const r = await saveCallNotes(fp, notes); if (r.at) setSaved(r.at); });

  return (
    <details open={open} className="mt-4 rounded-lg border border-border bg-surface p-4">
      <summary className="cursor-pointer font-medium">Before the recruiter call</summary>
      <h3 className="mt-3 text-sm font-medium">Ask them</h3>
      <ol className="mt-1 list-decimal space-y-1.5 pl-5 text-sm">
        {prep.questions.map((q) => (
          <li key={q.id}>{q.ask}<span className="block text-xs text-fg-muted">{q.why}</span></li>
        ))}
      </ol>
      <h3 className="mt-4 text-sm font-medium">If they ask about salary</h3>
      <p className="mt-1 text-sm">{a.script}</p>
      {a.band && (
        <p className="mt-1 text-xs text-fg-muted">
          Based on {a.basis}: {a.currency} {k(a.band[0])} / {k(a.band[1])} / {k(a.band[2])} (low / middle / high){a.floor ? ` · your minimum ${a.currency} ${k(a.floor)}` : ""}.
        </p>
      )}
      {!a.band && a.basis && <p className="mt-1 text-xs text-fg-muted">Based on {a.basis}.</p>}
      {prep.focus.length > 0 && (
        <>
          <h3 className="mt-4 text-sm font-medium">Lead with these from your resume</h3>
          <ul className="mt-1 list-disc pl-5 text-sm">{prep.focus.map((f) => <li key={f}>{f}</li>)}</ul>
        </>
      )}
      <h3 className="mt-4 text-sm font-medium">Call notes</h3>
      <textarea className={`${input} mt-1 block h-28 w-full text-sm`} value={notes} onChange={(e) => setNotes(e.target.value)}
        placeholder="Client name, budget, team size, next steps…" aria-label="Call notes" />
      <div className="mt-2 flex items-center gap-3 text-sm">
        <button type="button" onClick={save} disabled={busy || notes === prep.notes && !!saved} className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2 disabled:opacity-60">{busy ? "Saving…" : "Save notes"}</button>
        {saved && <span className="text-xs text-fg-muted">Saved {saved.slice(0, 16).replace("T", " ")}</span>}
      </div>
    </details>
  );
}
