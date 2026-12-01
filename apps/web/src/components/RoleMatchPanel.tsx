import { deepCompare } from "@/lib/actions";
import type { DeepCompare, RoleMatch } from "@/lib/api";

const DOMAIN: Record<string, string> = {
  payments: "payments", fintech: "fintech", crypto: "crypto / web3", ecommerce: "e-commerce", logistics: "logistics",
  data_ml: "data / ML", security: "security", devtools: "infra / dev tools", healthtech: "health tech", gaming: "gaming",
  adtech: "ads / martech", saas: "B2B SaaS",
};
const pct = (n: number) => `${Math.round(n * 100)}%`;
const VERDICT: Record<string, string> = { strong: "bg-good/15 text-good", partial: "bg-ok/15 text-ok", missing: "bg-red-500/10 text-red-500" };

export function RoleMatchPanel({ fp, role, deep, llm }: { fp: string; role: RoleMatch; deep: DeepCompare | null; llm: boolean }) {
  const covered = role.demands.filter((d) => d.resume_line).length;
  return (
    <section className="mt-4 rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-medium">How your experience matches this role</h2>
        <span className="text-sm text-fg-muted">role match {pct(role.score)}</span>
      </div>

      <h3 className="mt-3 text-sm font-medium">Responsibilities ({covered} of {role.demands.length} shown in your resume)</h3>
      <ul className="mt-1 space-y-2">
        {role.demands.map((d) => (
          <li key={d.signal} className="grid gap-1 rounded-md border border-border p-2 text-sm sm:grid-cols-2 sm:gap-3">
            <div><span className="text-xs text-fg-muted">The job: {d.label}</span><p>“{d.jd_line}”</p></div>
            <div>
              <span className={`text-xs ${d.resume_line ? "text-good" : "text-red-500"}`}>{d.resume_line ? "Your resume" : "Not shown in your resume"}</span>
              {d.resume_line && <p className="text-fg-muted">“{d.resume_line}”</p>}
            </div>
          </li>
        ))}
        {role.demands.length === 0 && <li className="text-sm text-fg-muted">The description doesn&apos;t spell out responsibilities clearly.</li>}
      </ul>

      <div className="mt-4 grid gap-4 sm:grid-cols-3">
        <div>
          <h3 className="text-sm font-medium">Nature of the role</h3>
          <div className="relative mt-3 h-2 rounded-full bg-surface-2" aria-label={`Role ${pct(role.jd_mgmt)} management, you ${pct(role.resume_mgmt)}`}>
            <span className="absolute -top-1.5 h-5 w-1 rounded bg-fg" style={{ left: `calc(${role.jd_mgmt * 100}% - 2px)` }} title={`This role: ${pct(role.jd_mgmt)} management`} />
            <span className="absolute -top-1 h-4 w-4 rounded-full border-2 border-surface bg-accent" style={{ left: `calc(${role.resume_mgmt * 100}% - 8px)` }} title={`Your resume: ${pct(role.resume_mgmt)} management`} />
          </div>
          <div className="mt-1 flex justify-between text-[11px] text-fg-muted"><span>hands-on</span><span>people & strategy</span></div>
          <p className="mt-1 text-xs text-fg-muted">Role ~{pct(role.jd_mgmt)} management (bar) · you ~{pct(role.resume_mgmt)} (dot)</p>
        </div>
        <div>
          <h3 className="text-sm font-medium">Domain</h3>
          <div className="mt-1 flex flex-wrap gap-1">
            {role.jd_domains.length ? role.jd_domains.map((d) => (
              <span key={d} className={`rounded-full px-2 py-0.5 text-xs ${role.resume_domains.includes(d) ? "bg-good/15" : "bg-surface-2"}`}>{DOMAIN[d] ?? d}{role.resume_domains.includes(d) && " ✓"}</span>
            )) : <span className="text-xs text-fg-muted">not stated</span>}
          </div>
          {role.resume_domains.length > 0 && <p className="mt-1 text-xs text-fg-muted">Yours: {role.resume_domains.map((d) => DOMAIN[d] ?? d).join(", ")}</p>}
        </div>
        <div>
          <h3 className="text-sm font-medium">Wording overlap</h3>
          <p className="mt-1 text-2xl font-semibold tabular-nums">{pct(role.parts.wording ?? 0)}</p>
          <p className="text-xs text-fg-muted">Your resume vs this job&apos;s language, relative to your best-matching job</p>
        </div>
      </div>

      <div className="mt-4 border-t border-border pt-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-medium">Deep compare with Claude</h3>
          <form action={deepCompare}><input type="hidden" name="fp" value={fp} />
            <button disabled={!llm} className="rounded-md border border-border px-3 py-1 text-sm hover:bg-surface-2 disabled:opacity-50">{deep ? "Run again" : "Compare"}</button></form>
        </div>
        {!llm && <p className="mt-1 text-xs text-fg-muted">Needs an LLM key on the server. Reads both texts and judges each requirement, quoting your resume.</p>}
        {deep && (
          <div className="mt-2 space-y-2 text-sm">
            <p><b className="capitalize">{deep.overall} fit.</b> {deep.summary}</p>
            <ul className="space-y-1">
              {deep.requirements.map((r) => (
                <li key={r.requirement} className="rounded-md border border-border p-2">
                  <span className={`mr-2 rounded px-1.5 py-0.5 text-xs ${VERDICT[r.verdict]}`}>{r.verdict}</span>{r.requirement}
                  {r.evidence && <p className="mt-1 text-xs text-fg-muted">“{r.evidence}”</p>}
                  <p className="mt-1 text-xs">{r.advice}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
