import { RepliesCard } from "@/components/RepliesCard";
import { ResumeGapsCard, type ResumeGaps } from "@/components/ResumeGapsCard";
import { HBars, Legend, RangeBars, SERIES, StackedColumns } from "@/components/charts";
import { api, STATUS_LABEL, type MarketReport, type PersonalReport, type Status } from "@/lib/api";

type CoverageReport = {
  total: number; multi_source: number; by_country: Record<string, number>; companies_by_country: Record<string, number>;
  alerts_missed_by_crawl: number | null; enabled: string[]; suggestions: string[];
  sources: { source: string; label: string; jobs: number; only_here: number; by_country: Record<string, number>; companies: number }[];
};

function Card({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <h2 className="font-medium">{title}</h2>
      {sub && <p className="mb-3 text-xs text-fg-muted">{sub}</p>}
      {children}
    </section>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-4">
      <p className="text-xs text-fg-muted">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
    </div>
  );
}

const pct = (n: number) => `${Math.round(n * 100)}%`;

export default async function AnalyticsPage() {
  let market: MarketReport | null = null;
  let me: PersonalReport | null = null;
  let cov: CoverageReport | null = null;
  let gaps: ResumeGaps | null = null;
  try {
    [market, me, cov] = await Promise.all([
      api<MarketReport>("/analytics/market"), api<PersonalReport>("/analytics/personal"),
      api<CoverageReport>("/analytics/coverage").catch(() => null),
    ]);
    gaps = await api<ResumeGaps>("/analytics/resume-gaps").catch(() => null);
  } catch (e) {
    return <p className="text-sm text-red-500">API unreachable: {String(e)}</p>;
  }
  const countries = ["SG", "MY"].filter((c) => market.weekly.some((w) => w.counts[c]));
  const funnelStages: Status[] = ["saved", "applied", "screening", "interviewing", "offer", "accepted"];

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Analytics</h1>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Active matching jobs" value={String(market.total_active)} />
        {Object.entries(market.by_country).map(([c, n]) => <Stat key={c} label={`In ${c}`} value={String(n)} />)}
        <Stat label="Your response rate" value={me.response_rate == null ? "–" : pct(me.response_rate)} />
      </div>

      <h2 className="pt-2 text-lg font-semibold">Market</h2>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="New matching postings per week" sub="By posting date, for the roles you search. Early weeks only count postings still open at your first crawl, so trends firm up after a few weekly crawls.">
          <div className="mb-3"><Legend items={countries.map((c, i) => ({ label: c, color: SERIES[i] }))} /></div>
          <StackedColumns data={market.weekly.map((w) => ({ label: w.week, values: w.counts }))} keys={countries} colors={SERIES} />
          <details className="mt-3 text-xs">
            <summary className="cursor-pointer text-fg-muted">Show data</summary>
            <table className="mt-2 w-full text-left tabular-nums">
              <thead className="text-fg-muted"><tr><th className="py-1">Week of</th>{countries.map((c) => <th key={c}>{c}</th>)}</tr></thead>
              <tbody>{market.weekly.map((w) => <tr key={w.week}><td className="py-0.5">{w.week}</td>{countries.map((c) => <td key={c}>{w.counts[c] ?? 0}</td>)}</tr>)}</tbody>
            </table>
          </details>
        </Card>

        <Card title="Most requested skills" sub="Postings in the last 4 weeks (bar) vs the 4 weeks before (tick).">
          <HBars rows={market.skills.slice(0, 12).map((s) => ({ label: s.skill, value: s.recent, compare: s.previous }))} compareLabel="previous 4 weeks" />
        </Card>

        <Card title="Salary bands by market and level" sub="Only listed salaries; groups with at least 5 postings.">
          {market.salary_bands.length ? (
            <RangeBars unit={market.salary_bands[0].currency}
              rows={market.salary_bands.map((b) => ({ label: b.key, lo: b.p25, mid: b.p50, hi: b.p75, n: b.n }))} />
          ) : <p className="text-sm text-fg-muted">Not enough listed salaries yet.</p>}
        </Card>

        <Card title="Who is hiring most" sub="New matching postings in the last 4 weeks.">
          <HBars rows={market.companies.slice(0, 10).map((c) => ({ label: c.company, value: c.new_postings, note: `${c.active} active` }))} />
        </Card>
      </div>

      {cov && (
        <>
          <h2 className="pt-2 text-lg font-semibold">Coverage</h2>
          <Card title="Where your jobs come from"
            sub={`${cov.total} active jobs from ${Object.entries(cov.companies_by_country).map(([c, n]) => `${n} companies in ${c}`).join(", ")}. "Only here" = no other source found it: the jobs you'd miss without that source.`}>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm tabular-nums">
                <thead className="text-xs text-fg-muted"><tr><th className="py-1 pr-3 font-normal">Source</th><th className="pr-3 font-normal">Jobs</th><th className="pr-3 font-normal">Only here</th><th className="pr-3 font-normal">MY</th><th className="pr-3 font-normal">SG</th><th className="font-normal">Companies</th></tr></thead>
                <tbody className="divide-y divide-border">
                  {cov.sources.map((r) => (
                    <tr key={r.source}><td className="py-1.5 pr-3">{r.label}</td><td className="pr-3">{r.jobs}</td><td className="pr-3">{r.only_here}</td><td className="pr-3">{r.by_country.MY ?? 0}</td><td className="pr-3">{r.by_country.SG ?? 0}</td><td>{r.companies}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
            {cov.alerts_missed_by_crawl != null && (
              <p className="mt-3 text-sm"><b>{pct(cov.alerts_missed_by_crawl)}</b> of the jobs in your LinkedIn / JobStreet alerts weren&apos;t found by the crawl. That&apos;s roughly what you&apos;d miss without alerts.</p>
            )}
            {cov.suggestions.length > 0 && (
              <ul className="mt-3 list-disc pl-5 text-sm text-fg-muted">{cov.suggestions.map((s) => <li key={s}>{s}</li>)}</ul>
            )}
          </Card>
        </>
      )}

      {gaps && gaps.jobs > 0 && <ResumeGapsCard gaps={gaps} />}

      <h2 className="pt-2 text-lg font-semibold">Your search</h2>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Funnel" sub="Applications that reached each stage.">
          <HBars rows={funnelStages.map((s) => ({ label: STATUS_LABEL[s], value: me.funnel[s] ?? 0 }))} />
          {me.median_days_to_response != null && (
            <p className="mt-3 text-sm text-fg-muted">Median time to first response: <b className="text-fg">{me.median_days_to_response} days</b></p>
          )}
        </Card>
        <Card title="Response rate by level" sub="Share of submitted applications that got a screening or interview.">
          {me.by_level.length ? (
            <HBars rows={me.by_level.map((s) => ({ label: s.key, value: s.rate, note: `${s.responded}/${s.applied} responded` }))} format={pct} />
          ) : <p className="text-sm text-fg-muted">Apply to a few jobs and move them along the tracker to see this.</p>}
        </Card>
        {me.stale.length > 0 && (
          <Card title="Waiting a long time" sub="Applied 3+ weeks ago with no response. Consider a follow-up, or mark them ghosted.">
            <ul className="space-y-1 text-sm">
              {me.stale.map((a) => <li key={a.application_id}>{a.title} · {a.company} <span className="text-fg-muted">({a.days_since_applied} days)</span></li>)}
            </ul>
          </Card>
        )}
      </div>
      {me.what_gets_replies && <RepliesCard dims={me.what_gets_replies} />}
    </section>
  );
}
