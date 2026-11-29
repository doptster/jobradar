import { api, formatSalary, type JobPage } from "@/lib/api";

type SP = Record<string, string | string[] | undefined>;

const COUNTRIES = ["MY", "SG"];
const LEVELS = ["senior", "lead", "staff", "principal", "manager", "head", "director"];

function toQuery(sp: SP): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(sp)) {
    for (const x of Array.isArray(v) ? v : v ? [v] : []) if (x !== "") q.append(k, x);
  }
  return q.toString();
}

export default async function JobsPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  let page: JobPage = { items: [], total: 0 };
  let error: string | null = null;
  try {
    page = await api<JobPage>(`/jobs?${toQuery(sp)}`);
  } catch (e) {
    error = String(e);
  }
  const sel = (k: string) => new Set([sp[k]].flat().filter(Boolean) as string[]);

  return (
    <section>
      <h1 className="text-2xl font-semibold">Jobs</h1>
      <form className="mt-4 grid gap-3 rounded-lg border border-border bg-surface p-4 sm:grid-cols-2 lg:grid-cols-4">
        <input name="q" defaultValue={(sp.q as string) ?? ""} placeholder="Title or company"
          className="rounded-md border border-border bg-bg px-3 py-2 text-sm" />
        <select name="country" multiple defaultValue={[...sel("country")]}
          className="rounded-md border border-border bg-bg px-3 py-2 text-sm">
          {COUNTRIES.map((c) => <option key={c}>{c}</option>)}
        </select>
        <select name="level" multiple defaultValue={[...sel("level")]}
          className="rounded-md border border-border bg-bg px-3 py-2 text-sm">
          {LEVELS.map((l) => <option key={l}>{l}</option>)}
        </select>
        <div className="flex flex-col gap-2 text-sm">
          <input name="min_salary" type="number" defaultValue={(sp.min_salary as string) ?? ""}
            placeholder="Min monthly salary" className="rounded-md border border-border bg-bg px-3 py-2" />
          <label className="flex items-center gap-2">
            <input type="checkbox" name="include_estimated" value="true"
              defaultChecked={sp.include_estimated !== "false"} /> include estimated
          </label>
        </div>
        <button className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white sm:col-span-2 lg:col-span-4">
          Filter
        </button>
      </form>

      {error && <p className="mt-4 text-sm text-red-500">API unreachable: {error}</p>}
      <p className="mt-4 text-sm text-fg-muted">{page.total} jobs</p>
      <ul className="mt-2 divide-y divide-border rounded-lg border border-border bg-surface">
        {page.items.map((j) => {
          const sal = formatSalary(j);
          return (
            <li key={j.fingerprint} className="flex flex-col gap-1 p-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <a href={j.url} target="_blank" rel="noreferrer" className="font-medium hover:text-accent">{j.title}</a>
                <div className="text-sm text-fg-muted">
                  {j.company} · {j.city ? `${j.city}, ` : ""}{j.country} · {j.level}
                </div>
              </div>
              <div className="text-sm">
                {sal ? (
                  <span className={sal.estimated ? "text-estimated" : ""}>
                    {sal.estimated ? "est. " : ""}{sal.text}
                  </span>
                ) : <span className="text-fg-muted">salary unknown</span>}
              </div>
            </li>
          );
        })}
        {page.items.length === 0 && !error && (
          <li className="p-6 text-center text-sm text-fg-muted">No jobs yet — run <code>jobradar crawl</code>.</li>
        )}
      </ul>
    </section>
  );
}
