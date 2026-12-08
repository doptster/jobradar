import { addSalaryPoint, deleteSalaryPoint } from "@/lib/actions";
import type { SalaryData, SalaryPoint } from "@/lib/api";

const NAME: Record<string, string> = { MY: "Malaysia", SG: "Singapore" };
const field = "rounded-md border border-border bg-bg px-2 py-1.5 text-sm";
const n = (v: number | null) => (v == null ? "?" : v.toLocaleString("en"));

/** Salary data per market, and salaries you know first-hand (they only train estimates). */
export function SalaryDataCard({ data, points }: { data: SalaryData; points: SalaryPoint[] }) {
  return (
    <section id="salary-data" className="rounded-lg border border-border bg-surface p-4">
      <h2 className="font-medium">Salary data</h2>
      <p className="text-xs text-fg-muted">
        Estimates for jobs that don&apos;t list pay are learned from jobs that do. A market gets estimates once it has enough listed salaries.
      </p>
      <ul className="mt-3 space-y-2 text-sm">
        {Object.entries(data.countries).map(([c, d]) => (
          <li key={c}>
            <div className="flex flex-wrap justify-between gap-2">
              <span><b>{NAME[c] ?? c}</b>: {d.rows} listed {d.rows === 1 ? "salary" : "salaries"}{d.from_you > 0 && <span className="text-fg-muted"> ({d.from_you} from you)</span>}</span>
              <span className={d.estimates_on ? "text-good" : "text-fg-muted"}>
                {!data.enabled ? "estimates off in config" : d.derived ? `estimates from ${NAME[d.derived.from] ?? d.derived.from} pay` : d.estimates_on ? (d.rows < d.low_confidence_below ? "estimates on, low confidence" : "estimates on") : `${d.needed - d.rows} more needed for estimates`}
              </span>
            </div>
            {d.derived && (
              <p className="mt-0.5 text-xs text-fg-muted">
                {NAME[d.derived.from] ?? d.derived.from} pay × {d.derived.ratio}
                {d.derived.fitted_on > 0 ? `, fitted to your ${d.derived.fitted_on} ${c} salaries` : ", set in config"}. Low confidence; real {c} estimates take over at {d.needed} salaries ({d.needed - d.rows} to go).
              </p>
            )}
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-2" role="img" aria-label={`${d.rows} of ${d.needed}`}>
              <div className={`h-full ${d.estimates_on ? "bg-good" : "bg-accent"}`} style={{ width: `${Math.min(100, (d.rows / Math.max(1, d.needed)) * 100)}%` }} />
            </div>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-fg-muted">
        Ways to add more: turn on JobStreet / LinkedIn alert emails (their salaries count), add a salary to jobs you add by hand, or add numbers you know below.
      </p>

      <h3 className="mt-4 text-sm font-medium">Salaries you know</h3>
      <p className="text-xs text-fg-muted">An offer, a recruiter&apos;s budget, a friend&apos;s pay. Used only to train estimates, never shown as a job. Kept on your server.</p>
      {points.length > 0 && <PointList points={[...points].reverse().slice(0, 5)} />}
      {points.length > 5 && (
        <details className="text-sm">
          <summary className="cursor-pointer py-1 text-xs text-fg-muted">{points.length - 5} more</summary>
          <PointList points={[...points].reverse().slice(5)} />
        </details>
      )}
      <form action={addSalaryPoint} className="mt-3 grid gap-2 sm:grid-cols-6">
        <input name="title" required placeholder="Title, e.g. Engineering Manager" className={`${field} sm:col-span-4`} aria-label="Title" />
        <select name="country" defaultValue="MY" className={`${field} sm:col-span-2`} aria-label="Country">
          <option value="MY">Malaysia</option><option value="SG">Singapore</option>
        </select>
        <input name="min" inputMode="numeric" placeholder="From" className={`${field} sm:col-span-2`} aria-label="From" />
        <input name="max" inputMode="numeric" placeholder="To" className={`${field} sm:col-span-2`} aria-label="To" />
        <select name="currency" defaultValue="MYR" className={field} aria-label="Currency">
          {["MYR", "SGD", "USD"].map((c) => <option key={c}>{c}</option>)}
        </select>
        <select name="period" defaultValue="monthly" className={field} aria-label="Per">
          <option value="monthly">/ month</option><option value="annual">/ year</option>
        </select>
        <input name="note" placeholder="Note (optional), e.g. offer from a KL fintech" className={`${field} sm:col-span-4`} aria-label="Note" />
        <button className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2 sm:col-span-2">Add salary</button>
      </form>
    </section>
  );
}

function PointList({ points }: { points: SalaryPoint[] }) {
  return (
    <ul className="mt-2 divide-y divide-border text-sm">
      {points.map((p) => (
        <li key={p.id} className="flex items-start justify-between gap-2 py-2">
          <div className="min-w-0">
            <p>{p.title} · {p.country} · {p.currency} {n(p.min)}–{n(p.max)}/{p.period === "annual" ? "yr" : "mo"}</p>
            {p.note && <p className="text-xs text-fg-muted">{p.note}</p>}
          </div>
          <form action={deleteSalaryPoint}>
            <input type="hidden" name="id" value={p.id} />
            <button className="text-xs text-fg-muted hover:text-red-500" aria-label={`Remove ${p.title}`}>Remove</button>
          </form>
        </li>
      ))}
    </ul>
  );
}
