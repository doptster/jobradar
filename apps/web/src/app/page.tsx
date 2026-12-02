import Link from "next/link";
import { Chip } from "@/components/Chip";
import { FitBadge } from "@/components/FitBadge";
import { SalaryText } from "@/components/SalaryText";
import { StatusPill } from "@/components/StatusPill";
import { Chance } from "@/components/Chance";
import { WorkAuthBadge } from "@/components/WorkAuthBadge";
import { crawlNow, trackJob } from "@/lib/actions";
import { api, since, type JobPage, type PrefsOut, type Stats, type TopPick } from "@/lib/api";

type SP = Record<string, string | string[] | undefined>;

const COUNTRIES = ["MY", "SG"];
const LEVELS = ["senior", "lead", "staff", "principal", "manager", "head", "director"];
const PAGE = 30;

const list = (v: SP[string]) => (Array.isArray(v) ? v : v ? [v] : []);

function qs(sp: SP, patch: Record<string, string | null> = {}): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(sp)) for (const x of list(v)) if (x !== "") q.append(k, x);
  for (const [k, v] of Object.entries(patch)) {
    q.delete(k);
    if (v != null) q.set(k, v);
  }
  return q.toString();
}

export default async function JobsPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const offset = Number(sp.offset ?? 0) || 0;
  let page: JobPage = { items: [], total: 0, hidden: 0 };
  let stats: Stats | null = null;
  let picks: TopPick[] = [];
  let onboarded = true;
  let error: string | null = null;
  try {
    [page, stats] = await Promise.all([
      api<JobPage>(`/jobs?${qs(sp, { limit: String(PAGE), offset: String(offset), include_estimated: sp.est === "0" ? "false" : null, est: null })}`),
      api<Stats>("/stats"),
    ]);
    picks = await api<TopPick[]>("/jobs/top-picks").catch(() => []);
    onboarded = (await api<PrefsOut>("/preferences").catch(() => ({ onboarded: true }) as PrefsOut)).onboarded;
  } catch (e) {
    error = String(e);
  }
  const sel = (k: string) => new Set(list(sp[k]));

  return (
    <section>
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Jobs</h1>
          {stats && (
            <p className="mt-1 text-sm text-fg-muted">
              {stats.active_jobs} active · {stats.new_this_week} new this week
              {stats.last_crawl && <> · last crawl {since(stats.last_crawl.started_at)}{!stats.last_crawl.finished_at && " (running…)"}</>}
            </p>
          )}
        </div>
        <form action={crawlNow}>
          <button className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2">Crawl now</button>
        </form>
      </header>

      {!onboarded && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-accent/40 bg-accent/5 p-4">
          <p className="text-sm"><b>Make these results yours.</b> Upload your resume and set your targets; it takes about two minutes.</p>
          <Link href="/welcome" className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white">Set up</Link>
        </div>
      )}
      {sp.welcome && stats?.last_crawl && !stats.last_crawl.finished_at && (
        <p className="mt-4 rounded-lg border border-border bg-surface p-4 text-sm">Your first crawl is running. It takes about 3 minutes; refresh to see new jobs.</p>
      )}
      {!error && offset === 0 && (
        <section className="mt-4 rounded-lg border border-good/40 bg-good/5 p-4">
          <h2 className="font-medium">Apply now</h2>
          {picks.length ? (
            <ul className="mt-2 grid gap-2 md:grid-cols-2">
              {picks.map((p) => (
                <li key={p.job.fingerprint} className="flex gap-3 rounded-md border border-border bg-surface p-3">
                  <FitBadge score={p.job.fit?.score} />
                  <div className="min-w-0">
                    <Link href={`/jobs/${p.job.fingerprint}`} className="font-medium hover:text-accent">{p.job.title}</Link>
                    <p className="text-sm text-fg-muted">{p.job.company} · <SalaryText job={p.job} /></p>
                    <p className="text-xs text-fg-muted">{p.why}</p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-sm text-fg-muted">Nothing clears the bar this week (fit ≥ 80, your levels, posted in the last 3 weeks, pay at or above your floor). The list below is still worth a look.</p>
          )}
        </section>
      )}

      <form className="mt-4 space-y-3 rounded-lg border border-border bg-surface p-4">
        <div className="flex flex-wrap gap-2">
          <input name="q" defaultValue={(sp.q as string) ?? ""} placeholder="Search title or company"
            className="min-w-0 flex-1 rounded-md border border-border bg-bg px-3 py-2 text-sm" />
          <select name="sort" defaultValue={(sp.sort as string) ?? "fit"} className="rounded-md border border-border bg-bg px-2 py-2 text-sm">
            <option value="fit">Best fit</option>
            <option value="chance">Best interview chance</option>
            <option value="recent">Newest</option>
            <option value="salary">Highest salary</option>
          </select>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {COUNTRIES.map((c) => <Chip key={c} name="country" value={c} checked={sel("country").has(c)} />)}
          <span className="mx-1 h-5 w-px bg-border" />
          {LEVELS.map((l) => <Chip key={l} name="level" value={l} checked={sel("level").has(l)} />)}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <input name="min_salary" type="number" step="1000" defaultValue={(sp.min_salary as string) ?? ""} placeholder="Min salary / month"
            className="w-44 rounded-md border border-border bg-bg px-3 py-2" />
          <label className="flex items-center gap-2"><input type="checkbox" name="est" value="0" defaultChecked={sp.est === "0"} /> listed salaries only</label>
          <select name="min_fit" defaultValue={(sp.min_fit as string) ?? ""} className="rounded-md border border-border bg-bg px-2 py-2">
            <option value="">Any fit</option>
            <option value="50">Fit ≥ 50</option>
            <option value="70">Fit ≥ 70</option>
            <option value="85">Fit ≥ 85</option>
          </select>
          <button className="ml-auto rounded-md bg-accent px-4 py-2 font-medium text-white">Apply filters</button>
        </div>
      </form>

      {error && <p className="mt-4 text-sm text-red-500">API unreachable: {error}</p>}
      <p className="mt-4 text-sm text-fg-muted">
        {page.total} jobs
        {page.hidden > 0 && (sp.show_hidden === "true"
          ? <> · including {page.hidden} hidden by your <Link className="text-accent" href="/tuning">tuning</Link> · <Link className="text-accent" href={`/?${qs(sp, { show_hidden: null, offset: null })}`}>hide them</Link></>
          : <> · {page.hidden} hidden by your <Link className="text-accent" href="/tuning">tuning</Link> · <Link className="text-accent" href={`/?${qs(sp, { show_hidden: "true", offset: null })}`}>show</Link></>)}
      </p>
      <ul className="mt-2 divide-y divide-border overflow-hidden rounded-lg border border-border bg-surface">
        {page.items.map((j) => (
          <li key={j.fingerprint} className="flex gap-3 p-4">
            <FitBadge score={j.fit?.score} />
            <div className="min-w-0 flex-1">
              <Link href={`/jobs/${j.fingerprint}`} className="font-medium hover:text-accent">{j.title}</Link>
              <div className="text-sm text-fg-muted">
                {j.company} · {j.city ? `${j.city}, ` : ""}{j.country}{j.work_mode === "remote" ? " · remote" : ""} · {j.level} · {since(j.posted_at ?? j.first_seen)}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm"><SalaryText job={j} /><span className="text-fg-muted"><Chance fit={j.fit} /></span><WorkAuthBadge wa={j.fit?.work_auth} /></div>
              {j.fit && j.fit.reasons.length > 0 && (
                <p className="mt-1 truncate text-xs text-fg-muted">{j.fit.reasons.slice(0, 2).join(" · ")}</p>
              )}
            </div>
            <div className="shrink-0 self-center">
              {j.application_status ? (
                <StatusPill status={j.application_status} />
              ) : (
                <form action={trackJob}>
                  <input type="hidden" name="fingerprint" value={j.fingerprint} />
                  <button className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2">Save</button>
                </form>
              )}
            </div>
          </li>
        ))}
        {page.items.length === 0 && !error && (
          <li className="p-6 text-center text-sm text-fg-muted">No jobs match. Loosen the filters or click “Crawl now”.</li>
        )}
      </ul>
      {page.total > PAGE && (
        <nav className="mt-4 flex justify-between text-sm">
          {offset > 0 ? <Link className="text-accent" href={`/?${qs(sp, { offset: String(Math.max(0, offset - PAGE)) })}`}>← Previous</Link> : <span />}
          <span className="text-fg-muted">{offset + 1}–{Math.min(offset + PAGE, page.total)} of {page.total}</span>
          {offset + PAGE < page.total ? <Link className="text-accent" href={`/?${qs(sp, { offset: String(offset + PAGE) })}`}>Next →</Link> : <span />}
        </nav>
      )}
    </section>
  );
}
