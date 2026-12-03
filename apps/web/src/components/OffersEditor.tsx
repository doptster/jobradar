"use client";

import { useEffect, useRef, useState, useTransition } from "react";
import { previewOffers, saveOffers } from "@/lib/actions";
import type { Comparison, Offer, OffersOut } from "@/lib/api";
import { input } from "./PrefsEditor";

const money = (n: number, cur: string) => `${cur} ${Math.round(n).toLocaleString("en")}`;
const valid = (o: Offer) => o.base_monthly > 0 && o.months_per_year >= 12 && o.months_per_year <= 24;
const blank = (over: Partial<Offer> = {}): Offer => ({
  id: Math.random().toString(36).slice(2, 10), label: "", application_id: null, country: "MY", currency: "",
  base_monthly: 0, months_per_year: 12, bonus_pct: 0, equity_per_year: 0, allowances_monthly: 0,
  on_ep: false, no_retirement: false, costs_monthly: 0, notes: "", ...over,
});

function Num({ label, value, onChange, hint }: { label: string; value: number; onChange: (n: number) => void; hint?: string }) {
  // its own text, so "7." can be typed on the way to "7.5"
  const [text, setText] = useState(value ? String(value) : "");
  return (
    <label className="block text-xs text-fg-muted">
      {label}
      <input type="text" inputMode="decimal" className={`${input} mt-0.5 block w-full text-sm text-fg`} value={text} placeholder="0"
        onChange={(e) => { const s = e.target.value.replace(/[^\d.]/g, ""); setText(s); const v = Number(s); onChange(Number.isFinite(v) ? v : 0); }} />
      {hint && <span className="mt-0.5 block text-[11px]">{hint}</span>}
    </label>
  );
}

export function OffersEditor({ initial, from }: { initial: OffersOut; from?: { id: string; label: string; country: "MY" | "SG" } }) {
  const [offers, setOffers] = useState<Offer[]>(() => {
    const has = from && initial.offers.some((o) => o.application_id === from.id);
    return from && !has ? [...initial.offers, blank({ label: from.label, application_id: from.id, country: from.country })] : initial.offers;
  });
  const [cmp, setCmp] = useState<Comparison>(initial.comparison);
  const [saved, setSaved] = useState(JSON.stringify(initial.offers));
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, start] = useTransition();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      const r = await previewOffers(offers.filter(valid));
      if (!("error" in r)) setCmp(r);
    }, 400);
    return () => { if (timer.current) clearTimeout(timer.current); };
  }, [offers]);

  const set = (id: string, patch: Partial<Offer>) => setOffers((xs) => xs.map((o) => (o.id === id ? { ...o, ...patch } : o)));
  const save = () => start(async () => {
    const bad = offers.find((o) => !valid(o));
    if (bad) { setMsg(`Check "${bad.label || "Offer"}": base pay above 0 and 12 to 24 months paid.`); return; }
    const r = await saveOffers(offers.map((o) => ({ ...o, label: o.label || "Offer" })));
    if ("error" in r) setMsg(r.error); else { setSaved(JSON.stringify(r.offers)); setMsg("Saved."); }
  });
  const dirty = JSON.stringify(offers) !== saved;
  const row = (id: string) => cmp.rows.find((r) => r.offer.id === id);
  const you = cmp.currency;

  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        {offers.map((o) => {
          const r = row(o.id), cur = o.currency || (o.country === "SG" ? "SGD" : "MYR");
          return (
            <div key={o.id} className="min-w-0 rounded-lg border border-border bg-surface p-4" data-offer={o.id}>
              <div className="flex flex-wrap items-center gap-2">
                <input aria-label="Offer name" className={`${input} min-w-0 flex-1 basis-40 font-medium`} value={o.label} placeholder="Company, role" onChange={(e) => set(o.id, { label: e.target.value })} />
                <select aria-label="Country" className={input} value={o.country} onChange={(e) => set(o.id, { country: e.target.value as Offer["country"], on_ep: false, currency: "" })}>
                  <option value="MY">Malaysia</option><option value="SG">Singapore</option>
                </select>
                <button type="button" aria-label="Remove offer" className="text-xs text-fg-muted hover:text-red-500" onClick={() => setOffers((xs) => xs.filter((x) => x.id !== o.id))}>Remove</button>
              </div>
              <div className="mt-3 grid grid-cols-2 gap-2">
                <Num label={`Base pay a month (${cur})`} value={o.base_monthly} onChange={(n) => set(o.id, { base_monthly: n })} />
                <Num label="Months paid a year" value={o.months_per_year} onChange={(n) => set(o.id, { months_per_year: n })} hint={o.months_per_year < 12 || o.months_per_year > 24 ? "Between 12 and 24" : "13 = a 13th month / AWS"} />
                <Num label="Target bonus (% of base)" value={o.bonus_pct} onChange={(n) => set(o.id, { bonus_pct: n })} />
                <Num label={`Equity a year (${cur})`} value={o.equity_per_year} onChange={(n) => set(o.id, { equity_per_year: n })} hint="the value that vests each year" />
                <Num label={`Allowances a month (${cur})`} value={o.allowances_monthly} onChange={(n) => set(o.id, { allowances_monthly: n })} />
                <Num label={`Your costs a month (${cur})`} value={o.costs_monthly} onChange={(n) => set(o.id, { costs_monthly: n })} hint="rent, transport, family: your own numbers" />
              </div>
              {o.country === "SG" ? (
                <label className="mt-2 flex items-center gap-2 text-sm"><input type="checkbox" checked={o.on_ep} onChange={(e) => set(o.id, { on_ep: e.target.checked })} /> On an Employment Pass (no CPF)</label>
              ) : (
                <label className="mt-2 flex items-center gap-2 text-sm"><input type="checkbox" checked={o.no_retirement} onChange={(e) => set(o.id, { no_retirement: e.target.checked })} /> No EPF on this offer</label>
              )}
              {r && (
                <div className="mt-3 border-t border-border pt-3 text-sm">
                  <table className="w-full">
                    <tbody>
                      {r.result.lines.map((l) => (
                        <tr key={l.label}><td className="py-0.5 text-fg-muted">{l.label}</td><td className={`text-right tabular-nums ${l.year < 0 ? "text-fg-muted" : ""}`}>{money(l.year, cur)}</td></tr>
                      ))}
                      <tr className="border-t border-border font-medium"><td className="pt-1">Left a year</td><td className="pt-1 text-right tabular-nums">{money(r.result.left, cur)}</td></tr>
                    </tbody>
                  </table>
                  <p className="mt-1 text-xs text-fg-muted">Tax is {(r.result.effective_tax_rate * 100).toFixed(1)}% of gross.{r.result.notes.length ? ` ${r.result.notes.join(" ")}` : ""}</p>
                </div>
              )}
            </div>
          );
        })}
        <button type="button" onClick={() => setOffers((xs) => [...xs, blank()])} className="min-h-24 rounded-lg border border-dashed border-border p-4 text-sm text-fg-muted hover:bg-surface-2">+ Add an offer</button>
      </div>

      {cmp.rows.length > 0 && (
        <div className="min-w-0 rounded-lg border border-border bg-surface p-4">
          <h2 className="font-medium">Side by side, in {you}</h2>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full min-w-[480px] text-sm">
              <thead className="text-left text-xs text-fg-muted"><tr><th className="py-1">Offer</th><th className="text-right">Gross a year</th><th className="text-right">Take-home a month</th><th className="text-right">Left a month</th></tr></thead>
              <tbody className="divide-y divide-border">
                {[...cmp.rows].sort((a, b) => b.left - a.left).map((r, i) => (
                  <tr key={r.offer.id}>
                    <td className="py-1.5">{r.offer.label || "Offer"}{i === 0 && cmp.rows.length > 1 && <span className="ml-2 rounded-full bg-good px-2 py-0.5 text-[11px] text-white">most left</span>}</td>
                    <td className="text-right tabular-nums">{money(r.gross, you)}</td>
                    <td className="text-right tabular-nums">{money(r.net_monthly, you)}</td>
                    <td className="text-right font-medium tabular-nums">{money(r.left_monthly, you)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {cmp.notes.length > 0 && <ul className="mt-2 list-disc pl-5 text-sm">{cmp.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          <p className="mt-2 text-xs text-fg-muted">
            Rates: {Object.entries(cmp.years).map(([c, y]) => `${c} ${y}`).join(" · ")}. Sources: {Object.values(cmp.sources).flat().map((s, i) => <a key={s.url} href={s.url} target="_blank" rel="noreferrer" className="text-accent">{i ? ", " : ""}{s.title}</a>)}. Only the standard reliefs are counted; currency conversion uses JobRadar&apos;s approximate rates.
          </p>
        </div>
      )}

      <div className="flex items-center gap-3">
        <button type="button" onClick={save} disabled={busy || !dirty} className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-60">{busy ? "Saving…" : "Save offers"}</button>
        {msg && <span role="status" className="text-sm text-fg-muted">{msg}</span>}
      </div>
    </div>
  );
}
