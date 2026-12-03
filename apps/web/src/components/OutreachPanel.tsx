"use client";

import Link from "next/link";
import { useState, useTransition } from "react";
import { draftOutreach, logOutreachSent } from "@/lib/actions";
import type { OutreachDraft, OutreachKind, OutreachKindInfo } from "@/lib/api";
import { CopyButton } from "./CopyButton";
import { input } from "./PrefsEditor";

/** Draft a message (referral ask, recruiter reply, follow-up…). You edit it and send it yourself. */
export function OutreachPanel({ fp, kinds, initialKind, contact = "", llm, open = false }: {
  fp: string; kinds: OutreachKindInfo[]; initialKind: OutreachKind; contact?: string; llm: boolean; open?: boolean;
}) {
  const [kind, setKind] = useState<OutreachKind>(initialKind);
  const [to, setTo] = useState(contact);
  const [d, setD] = useState<OutreachDraft | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [msg, setMsg] = useState<{ text: string; app?: string } | null>(null);
  const [busy, start] = useTransition();
  const info = kinds.find((k) => k.kind === kind);

  const draft = () => start(async () => {
    setMsg(null);
    const r = await draftOutreach(fp, kind, to || null);
    if ("error" in r) { setMsg({ text: r.error }); return; }
    setD(r); setSubject(r.subject); setBody(r.body);
  });
  const sent = () => start(async () => {
    const r = await logOutreachSent(fp, kind, subject, body);
    setMsg("error" in r ? { text: r.error } : { text: `Logged on your tracker card; follow-up set for ${r.follow_up_on}.`, app: r.application_id });
  });

  return (
    <details open={open} id="outreach" className="mt-4 rounded-lg border border-border bg-surface p-4">
      <summary className="cursor-pointer font-medium">Write to someone about this job</summary>
      <p className="mt-1 text-xs text-fg-muted">
        {llm ? "Drafted from your resume and what this job asks for." : "A short template filled from your resume (add an API key for a tailored draft)."} JobRadar never sends it: copy it, edit it, send it yourself.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <select aria-label="Kind of message" className={input} value={kind} onChange={(e) => { setKind(e.target.value as OutreachKind); setD(null); }}>
          {kinds.map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}
        </select>
        <input aria-label="Their name (optional)" className={`${input} min-w-0 flex-1`} value={to} onChange={(e) => setTo(e.target.value)} placeholder="Their name (optional)" />
        <button type="button" onClick={draft} disabled={busy} className="rounded-md bg-accent px-3 py-1.5 font-medium text-white disabled:opacity-60">{busy && !d ? "Drafting…" : d ? "Redraft" : "Draft it"}</button>
      </div>
      {info && <p className="mt-1 text-xs text-fg-muted">{info.when}.</p>}
      {d && (
        <div className="mt-3 space-y-2">
          {d.warnings.length > 0 && (
            <p className="rounded-md bg-amber-500/10 p-2 text-xs text-amber-800 dark:text-amber-300">
              Not in your resume, so check or remove: {d.warnings.join(", ")}
            </p>
          )}
          <input aria-label="Subject" className={`${input} block w-full text-sm`} value={subject} onChange={(e) => setSubject(e.target.value)} />
          <textarea aria-label="Message" className={`${input} block h-56 w-full text-sm`} value={body} onChange={(e) => setBody(e.target.value)} />
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <CopyButton text={`${subject}\n\n${body}`} />
            <button type="button" onClick={sent} disabled={busy} className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2 disabled:opacity-60">I sent it: log it</button>
          </div>
        </div>
      )}
      {msg && (
        <p role="status" className="mt-2 text-xs text-fg-muted">
          {msg.text} {msg.app && <Link href={`/tracker/${msg.app}`} className="text-accent">Open the card</Link>}
        </p>
      )}
    </details>
  );
}
