"use client";

import { useEffect, useState, useTransition } from "react";
import { emailPasswordStatus, removeEmailPassword, saveEmailPassword, type PasswordState } from "@/lib/actions";

// The mailbox app password, entered here instead of .env. Write-only: once saved it's
// never shown again, only "Saved", with Replace and Remove.
export function EmailPasswordBox() {
  const [state, setState] = useState<PasswordState | null>(null);
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState("");
  const [msg, setMsg] = useState("");
  const [pending, start] = useTransition();
  useEffect(() => { emailPasswordStatus().then(setState).catch(() => setState({ source: null, env: "" })); }, []);
  if (!state) return <p className="text-sm text-fg-muted">Checking the app password…</p>;
  const input = "rounded-md border border-border bg-bg px-3 py-2 text-sm";
  const btn = "rounded-md border border-border px-3 py-2 text-sm hover:bg-surface-2 disabled:opacity-50";
  if (state.source === "env") {
    return <p className="text-sm" id="mail-password"><span className="text-good">App password: set on the server</span> <span className="text-fg-muted">(in <code>.env</code> as <code>{state.env}</code>; it takes priority over one saved here).</span></p>;
  }
  if (state.source === "saved" && !editing) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-sm" id="mail-password">
        <span className="text-good">App password: saved ✓</span>
        <button type="button" className={btn} onClick={() => { setEditing(true); setMsg(""); }}>Replace</button>
        <button type="button" className={btn} disabled={pending} onClick={() => start(async () => { setState(await removeEmailPassword()); setMsg("Removed."); })}>Remove</button>
        {msg && <span className="text-fg-muted">{msg}</span>}
      </div>
    );
  }
  return (
    <form className="flex flex-wrap items-end gap-2" id="mail-password"
      onSubmit={(e) => { e.preventDefault(); start(async () => {
        const r = await saveEmailPassword(value);
        if (r.error) { setMsg(r.error); return; }
        setState(r); setValue(""); setEditing(false); setMsg("Saved. Now press Test connection.");
      }); }}>
      <label className="text-sm">App password
        <input type="password" autoComplete="off" spellCheck={false} className={`${input} mt-1 block w-64`} placeholder="abcd efgh ijkl mnop" value={value} onChange={(e) => setValue(e.target.value)} />
      </label>
      <button type="submit" className="rounded-md bg-accent px-3 py-2 text-sm text-white disabled:opacity-50" disabled={pending || value.trim().length < 4}>Save password</button>
      {editing && <button type="button" className={btn} onClick={() => { setEditing(false); setValue(""); }}>Cancel</button>}
      {msg && <span className="text-sm text-fg-muted">{msg}</span>}
      <p className="basis-full text-xs text-fg-muted">Saved encrypted on this JobRadar only, and never shown again. Not your normal Gmail password: create an app password (steps below).</p>
    </form>
  );
}
