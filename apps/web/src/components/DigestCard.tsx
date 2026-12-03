"use client";

import { useState, useTransition } from "react";
import { saveNotify, sendTestDigest } from "@/lib/actions";
import type { DigestPreview, NotifyPrefs } from "@/lib/api";
import { input } from "./PrefsEditor";

/** Settings > Weekly digest: one message a week with what changed. Nothing else is ever sent. */
export function DigestCard({ initial, preview }: { initial: NotifyPrefs; preview: DigestPreview | null }) {
  const [n, setN] = useState(initial);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, start] = useTransition();
  const set = (patch: Partial<NotifyPrefs>) => setN((p) => ({ ...p, ...patch }));
  const dirty = JSON.stringify(n) !== JSON.stringify(initial);
  const save = () => start(async () => { const r = await saveNotify(n); setMsg(r.error ?? "Saved."); });
  const test = () => start(async () => { const r = await sendTestDigest(); setMsg(r.reason); });

  return (
    <div id="digest" className="rounded-lg border border-border bg-surface p-4">
      <h2 className="font-medium">Weekly digest</h2>
      <p className="mt-1 text-sm text-fg-muted">
        After the weekly crawl, one message with new Apply-now picks, follow-ups due, closed jobs, salary changes, boards found and roles that look hard to fill. Skipped when nothing changed.
      </p>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input type="checkbox" checked={n.enabled} onChange={(e) => set({ enabled: e.target.checked })} /> Send me the weekly digest
      </label>
      <div className="mt-3 flex flex-wrap gap-3 text-sm">
        <label className="flex items-center gap-2">Send by
          <select className={input} value={n.channel} onChange={(e) => set({ channel: e.target.value as NotifyPrefs["channel"] })}>
            <option value="email">Email</option>
            <option value="telegram">Telegram</option>
          </select>
        </label>
        {n.channel === "email" ? (
          <label className="flex min-w-0 flex-1 items-center gap-2">To
            <input className={`${input} min-w-0 flex-1`} type="email" value={n.email_to} onChange={(e) => set({ email_to: e.target.value })} placeholder="empty = your email import address" />
          </label>
        ) : (
          <label className="flex min-w-0 flex-1 items-center gap-2">Chat id
            <input className={`${input} min-w-0 flex-1`} value={n.telegram_chat_id} onChange={(e) => set({ telegram_chat_id: e.target.value })} placeholder="message @userinfobot to find it" />
          </label>
        )}
      </div>
      {preview && !preview.secret_set && (
        <p className="mt-2 text-xs text-amber-700 dark:text-amber-400">
          {n.channel === "telegram" ? "The bot token" : "The Gmail app password"} isn&apos;t set on the server yet: add <code>{preview.secret_env}</code> to <code>.env</code> and restart.
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
        <button type="button" onClick={save} disabled={busy || !dirty} className="rounded-md bg-accent px-3 py-1.5 font-medium text-white disabled:opacity-60">Save</button>
        <button type="button" onClick={test} disabled={busy || dirty} title={dirty ? "Save first" : undefined} className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2 disabled:opacity-60">{busy ? "Working…" : "Send test now"}</button>
        {msg && <span role="status" className="text-xs text-fg-muted">{msg}</span>}
      </div>
      {preview && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-fg-muted">
            Preview the next digest{preview.last_sent ? ` (last sent ${preview.last_sent.slice(0, 10)})` : ""}
          </summary>
          <p className="mt-2 font-medium">{preview.subject}</p>
          <pre className="mt-1 max-h-80 overflow-auto whitespace-pre-wrap rounded-md bg-surface-2 p-3 text-xs">{preview.text}</pre>
          {preview.empty && <p className="mt-1 text-xs text-fg-muted">Nothing new right now, so the scheduled digest would be skipped.</p>}
        </details>
      )}
    </div>
  );
}
