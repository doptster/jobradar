import Link from "next/link";
import { cookies } from "next/headers";
import { Chip } from "@/components/Chip";
import { UrgencyBadge } from "@/components/UrgencyBadge";
import { FitBadge } from "@/components/FitBadge";
import { SalaryText } from "@/components/SalaryText";
import { StatusPill } from "@/components/StatusPill";
import { Chance } from "@/components/Chance";
import { WorkAuthBadge } from "@/components/WorkAuthBadge";
import { crawlNow, trackJob } from "@/lib/actions";
import { NotForMe } from "@/components/NotForMe";
import { GhostBadge } from "@/components/GhostBadge";
import { api, companyHref, salaryOf, since, type FeedbackSummary, type JobPage, type PrefsOut, type SalaryRange, type Stats, type TopPick, type WhatsNew } from "@/lib/api";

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

const money = (s: SalaryRange | null) => (s ? salaryOf({ salary: s, salary_estimate: null })?.text ?? "" : "none");

/** "What's new since your last visit" (baseline cookie set by the middleware). */
function NewsLine({ news, sp }: { news: WhatsNew; sp: SP }) {
  const bits: React.ReactNode[] = [];
  if (news.new_matches) bits.push(<Link key="n" className="text-accent" href={`/?${qs(sp, { new: "1", offset: null })}`}>{news.new_matches} new {news.new_matches === 1 ? "job" : "jobs"}</Link>);
  if (news.new_strong) bits.push(<span key="s">{news.new_strong} at your Apply-now fit</span>);
  if (news.new_picks.length) bits.push(<span key="p" className="text-good">{news.new_picks.length} new to apply to now</span>);
  if (news.closed.length) bits.push(<span key="c">{news.closed.length} saved {news.closed.length === 1 ? "job" : "jobs"} closed</span>);
  if (news.salaries.length) bits.push(<span key="m">{news.salaries.length} {news.salaries.length === 1 ? "salary" : "salaries"} added or changed</span>);
  return (
    <section className="mt-4 rounded-lg border border-accent/30 bg-accent/5 p-3 text-sm">
      <p>
        <b>Since your last visit</b> <span className="text-fg-muted">({since(news.since)})</span>:{" "}
        {bits.length ? bits.map((b, i) => <span key={i}>{i > 0 && " · "}{b}</span>) : <span className="text-fg-muted">nothing new yet.</span>}
      </p>
      {(news.closed.length > 0 || news.salaries.length > 0) && (
        <details className="mt-1">
          <summary className="cursor-pointer text-xs text-fg-muted">Details</summary>
          <ul className="mt-1 space-y-0.5 text-xs">
            {news.closed.map((j) => <li key={"c" + j.fingerprint}>Closed: <Link className="text-accent" href={`/jobs/${j.fingerprint}`}>{j.title}</Link> · {j.company}</li>)}
            {news.salaries.map((j) => (
              <li key={"s" + j.fingerprint}>Salary: <Link className="text-accent" href={`/jobs/${j.fingerprint}`}>{j.title}</Link> · {j.company}: {money(j.after)} <span className="text-fg-muted">(was {money(j.before)})</span></li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

export default async function JobsPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const lastMs = Number((await cookies()).get("jr_last_visit")?.value) || 0; // no cookie = first visit
  const lastVisit = lastMs ? new Date(lastMs).toISOString() : null;
  const onlyNew = sp.new === "1" && lastVisit;
  let news: WhatsNew | null = null;
  const offset = Number(sp.offset ?? 0) || 0;
  let page: JobPage = { items: [], total: 0, hidden: 0 };
  let stats: Stats | null = null;
  let picks: TopPick[] = [];
  let onboarded = true;
  let boardsFound = 0;
  let learned = 0;
  let similar = 0;
  let reasons: Record<string, string> = {};
  let prefsCur: string | null = null;
  let error: string | null = null;
  try {
    [page, stats] = await Promise.all([
      api<JobPage>(`/jobs?${qs(sp, { limit: String(PAGE), offset: String(offset), include_estimated: sp.est === "0" ? "false" : null, est: null, new: null, new_since: onlyNew ? lastVisit : null })}`),
      api<Stats>("/stats"),
    ]);
    // Apply now: within the same filters, shown as highlighted rows at the top of page 1
    if (offset === 0) picks = await api<TopPick[]>(`/jobs/top-picks?${qs(sp, { include_estimated: sp.est === "0" ? "false" : null, est: null, sort: null, offset: null, new: null, new_since: onlyNew ? lastVisit : null })}`).catch(() => []);
    if (lastVisit) news = await api<WhatsNew>(`/jobs/summary?since=${encodeURIComponent(lastVisit)}`).catch(() => null);
    const prefs = await api<PrefsOut>("/preferences").catch(() => null);
    boardsFound = (await api<unknown[]>("/boards/suggestions").catch(() => [])).length;
    learned = (await api<unknown[]>("/discover/titles").catch(() => [])).length;
    similar = (await api<unknown[]>("/discover/companies").catch(() => [])).length;
    reasons = (await api<FeedbackSummary>("/feedback").catch(() => null))?.reasons ?? {};
    onboarded = prefs?.onboarded ?? true;
    prefsCur = prefs?.preferences.search.salary.currency ?? null;
  } catch (e) {
    error = String(e);
  }
  const sel = (k: string) => new Set(list(sp[k]));
  const pickIds = new Set(picks.map((p) => p.job.fingerprint));
  const myCur = prefsCur ?? "MYR";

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
        <div className="flex gap-2">
        <Link href="/jobs/new" className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2">Add a job</Link>
        <form action={crawlNow}>
          <button className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2">Crawl now</button>
        </form>
        </div>
      </header>

      {!onboarded && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-accent/40 bg-accent/5 p-4">
          <p className="text-sm"><b>Make these results yours.</b> Upload your resume and set your targets; it takes about two minutes.</p>
          <Link href="/welcome" className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white">Set up</Link>
        </div>
      )}
      {news && <NewsLine news={news} sp={sp} />}
      {boardsFound > 0 && (
        <p className="mt-3 text-sm">
          <Link href="/settings#boards-found" className="text-accent underline">Job boards found for {boardsFound} compan{boardsFound === 1 ? "y" : "ies"} you&apos;ve seen</Link>
          <span className="text-fg-muted">: watch them to get all their jobs.</span>
        </p>
      )}
      {(learned > 0 || similar > 0) && (
        <p className="mt-2 text-sm" id="discover-line">
          <Link href="/tuning#discover" className="text-accent underline">
            {[learned > 0 && `${learned} title${learned === 1 ? "" : "s"}`, similar > 0 && `${similar} compan${similar === 1 ? "y" : "ies"}`].filter(Boolean).join(" and ")} like the jobs you saved
          </Link>
          <span className="text-fg-muted">: add them to find more.</span>
        </p>
      )}
      {sp.welcome && stats?.last_crawl && !stats.last_crawl.finished_at && (
        <p className="mt-4 rounded-lg border border-border bg-surface p-4 text-sm">Your first crawl is running. It takes about 3 minutes; refresh to see new jobs.</p>
      )}
      {/* keyed on the query so the uncontrolled inputs reset when a link changes the filters */}
      <form key={qs(sp)} className="mt-4 space-y-3 rounded-lg border border-border bg-surface p-4">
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
          <span className="mx-1 h-5 w-px bg-border" />
          {lastVisit && <Chip name="new" value="1" checked={sp.new === "1"} label="New since last visit" />}
          <Chip name="hard_to_fill" value="true" checked={sp.hard_to_fill === "true"} label="Hard to fill" />
          <Chip name="ghost" value="hide" checked={sp.ghost === "hide"} label="Hide “may not be active”" />
        </div>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <span className="flex">
            <input name="min_salary" type="number" step="1000" defaultValue={(sp.min_salary as string) ?? ""} placeholder="Min salary / month"
              aria-label="Minimum salary per month" className="w-40 rounded-l-md border border-border bg-bg px-3 py-2" />
            <select name="salary_currency" defaultValue={(sp.salary_currency as string) ?? myCur} aria-label="Salary currency"
              className="rounded-r-md border border-l-0 border-border bg-bg px-2 py-2">
              {["MYR", "SGD", "USD"].map((c) => <option key={c}>{c}</option>)}
            </select>
          </span>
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
        {offset === 0 && !error && (picks.length > 0
          ? <> · <span className="text-good">{picks.length} to apply to now</span> at the top (fit ≥ your bar, pay ≥ your minimum; <Link className="text-accent" href="/tuning">change</Link>)</>
          : <> · nothing clears your Apply-now bar right now (fit, recency, pay ≥ your minimum; <Link className="text-accent" href="/tuning">adjust in Tuning</Link>)</>)}
        {page.hidden > 0 && (sp.show_hidden === "true"
          ? <> · including {page.hidden} hidden by your <Link className="text-accent" href="/tuning">tuning</Link> · <Link className="text-accent" href={`/?${qs(sp, { show_hidden: null, offset: null })}`}>hide them</Link></>
          : <> · {page.hidden} hidden by your <Link className="text-accent" href="/tuning">tuning</Link> · <Link className="text-accent" href={`/?${qs(sp, { show_hidden: "true", offset: null })}`}>show</Link></>)}
      </p>
      <form id="compare-form" action="/compare" className="mt-2 flex flex-wrap items-center gap-2 text-sm">
        <button className="rounded-md border border-border px-3 py-1 hover:bg-surface-2">Compare ticked jobs</button>
        <span className="text-xs text-fg-muted">Tick 2 or 3 jobs below to see them side by side.</span>
      </form>
      <ul className="mt-2 divide-y divide-border rounded-lg border border-border bg-surface">
        {[...picks.map((p) => ({ j: p.job, why: p.why as string | null })), ...page.items.filter((j) => !pickIds.has(j.fingerprint)).map((j) => ({ j, why: null as string | null }))].map(({ j, why }) => (
          <li key={j.fingerprint} className={`flex gap-3 p-4 ${why ? "border-l-4 border-l-good bg-good/5" : ""}`}>
            <FitBadge score={j.fit?.score} />
            <div className="min-w-0 flex-1">
              <Link href={`/jobs/${j.fingerprint}`} className="font-medium hover:text-accent">{j.title}</Link>
              {lastMs > 0 && Date.parse(j.first_seen) > lastMs && <span className="ml-2 rounded-full bg-accent px-2 py-0.5 align-middle text-[11px] font-medium text-white">New</span>}
              <div className="text-sm text-fg-muted">
                <Link href={companyHref(j.company)} className="hover:text-accent">{j.company}</Link> · {j.city ? `${j.city}, ` : ""}{j.country}{j.work_mode === "remote" ? " · remote" : ""} · {j.level} · {since(j.posted_at ?? j.first_seen)}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm"><SalaryText job={j} /><span className="text-fg-muted"><Chance fit={j.fit} /></span><WorkAuthBadge wa={j.fit?.work_auth} /><UrgencyBadge u={j.urgency} /><GhostBadge g={j.ghost} />{j.sources.some((x) => x.startsWith("manual:")) && <span className="rounded-full bg-accent/10 px-2 py-0.5 text-xs text-accent">Added by you</span>}</div>
              {why ? (
                <p className="mt-1 text-xs"><span className="mr-1 rounded bg-good px-1.5 py-0.5 font-medium text-white">Apply now</span><span className="text-fg-muted">{why}</span></p>
              ) : j.fit && j.fit.reasons.length > 0 && (
                <p className="mt-1 truncate text-xs text-fg-muted">{j.fit.reasons.slice(0, 2).join(" · ")}</p>
              )}
            </div>
            <div className="flex shrink-0 flex-col items-end gap-1 self-center">
              <label className="flex items-center gap-1 text-xs text-fg-muted"><input type="checkbox" name="fp" value={j.fingerprint} form="compare-form" data-compare /> Compare</label>
              {j.application_status ? (
                <StatusPill status={j.application_status} />
              ) : (
                <>
                  <form action={trackJob}>
                    <input type="hidden" name="fingerprint" value={j.fingerprint} />
                    <button className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2">Save</button>
                  </form>
                  {Object.keys(reasons).length > 0 && <NotForMe fp={j.fingerprint} reasons={reasons} compact />}
                </>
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
