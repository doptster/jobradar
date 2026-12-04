import Link from "next/link";
import { notFound } from "next/navigation";
import { FindBoard } from "@/components/FindBoard";
import { FitBadge } from "@/components/FitBadge";
import { ReviewsPanel } from "@/components/ReviewsPanel";
import { AboutCompanyPanel } from "@/components/AboutCompanyPanel";
import { SalaryText } from "@/components/SalaryText";
import { StatusPill } from "@/components/StatusPill";
import { maybe, since, type Company, type CompanyAbout, type CompanyReviews, type Job } from "@/lib/api";

function Card({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <h2 className="font-medium">{title}</h2>
      {sub && <p className="mb-3 text-xs text-fg-muted">{sub}</p>}
      {children}
    </section>
  );
}

export default async function CompanyPage({ params }: { params: Promise<{ key: string }> }) {
  const { key } = await params;
  const c = await maybe<Company>(`/companies/${encodeURIComponent(decodeURIComponent(key))}`);
  if (!c) notFound();
  const [about, reviews] = await Promise.all([
    maybe<CompanyAbout>(`/prep/about?${new URLSearchParams({ company: c.name })}`).catch(() => null),
    maybe<CompanyReviews>(`/prep/reviews?company=${encodeURIComponent(c.name)}`).catch(() => null),
  ]);
  const max = Math.max(1, ...c.weekly.map((w) => w.new));

  return (
    <section className="space-y-4">
      <Link href="/" className="text-sm text-accent">← Jobs</Link>
      <header>
        <h1 className="text-2xl font-semibold">{c.name}</h1>
        <p className="text-sm text-fg-muted">
          {c.jobs.length} open {c.jobs.length === 1 ? "job" : "jobs"} · {c.closed} closed · hiring in {c.countries.join(", ")}
          {c.domains.length > 0 && <> · {c.domains.map((d) => d.replace("_", " ")).join(", ")}</>}
        </p>
      </header>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Open jobs" sub="Best fit first.">
          <JobList jobs={c.jobs.slice(0, 10)} />
          {c.jobs.length === 0 && <p className="py-2 text-sm text-fg-muted">No open jobs right now.</p>}
          {c.jobs.length > 10 && (
            <details className="mt-1 text-sm">
              <summary className="cursor-pointer text-accent">Show all {c.jobs.length}</summary>
              <JobList jobs={c.jobs.slice(10)} />
            </details>
          )}
        </Card>

        <div className="space-y-4">
          <Card title="New postings per week" sub="Jobs JobRadar first found each week (last 12 weeks).">
            <div className="flex h-24 items-end gap-1" role="img" aria-label={c.weekly.map((w) => `${w.week}: ${w.new}`).join(", ")}>
              {c.weekly.map((w) => (
                <div key={w.week} title={`Week of ${w.week}: ${w.new}`} className="flex-1 rounded-t bg-accent/70" style={{ height: `${Math.max(2, (w.new / max) * 100)}%`, opacity: w.new ? 1 : 0.25 }} />
              ))}
            </div>
            <p className="mt-1 flex justify-between text-[11px] text-fg-muted"><span>{c.weekly[0]?.week}</span><span>this week</span></p>
          </Card>

          {c.hard_to_fill > 0 && (
            <p className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
              <b>{c.hard_to_fill} of {c.visa_of}</b> open {c.visa_of === 1 ? "job looks" : "jobs look"} hard to fill (reposted, or open 6+ weeks).
              <span className="text-fg-muted"> Worth asking why on a call.</span>
            </p>
          )}
          <Card title="Visa and who may apply" sub={`From the wording of its ${c.visa_of} open ${c.visa_of === 1 ? "job" : "jobs"}.`}>
            {c.visa.length ? (
              <ul className="space-y-1 text-sm">{c.visa.map((v) => <li key={v.label}><b>{v.label}</b> on {v.jobs} of {c.visa_of}{v.quote && <span className="text-fg-muted"> · “{v.quote}”</span>}</li>)}</ul>
            ) : <p className="text-sm text-fg-muted">None of its open jobs limit who may apply.</p>}
          </Card>

          <Card title="Its job board">
            {c.watched ? <p className="text-sm">You watch its board, so new jobs arrive with every crawl.</p> : <FindBoard companyKey={c.key} fp={c.open_jobs[0] ?? ""} />}
          </Card>

          {c.applications.length > 0 && (
            <Card title="Your applications">
              <ul className="space-y-1 text-sm">{c.applications.map((a) => <li key={a.id} className="flex items-center justify-between gap-2"><Link href={`/tracker/${a.id}`} className="hover:text-accent">{a.title}</Link><StatusPill status={a.status} /></li>)}</ul>
            </Card>
          )}

          {c.recruiter_posts.length > 0 && (
            <Card title="Recruiter posts that may be this company" sub="A guess: recruiters often don't name the client. These read more like this company's job posts than any other company's. Ask the recruiter to confirm.">
              <ul className="space-y-2 text-sm">
                {c.recruiter_posts.map((g) => (
                  <li key={g.fingerprint}>
                    <Link href={`/jobs/${g.fingerprint}`} className="font-medium hover:text-accent">{g.title}</Link> <span className="text-fg-muted">· {g.company}</span>
                    <ul className="list-disc pl-5 text-xs text-fg-muted">{g.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>
      {about && <AboutCompanyPanel data={{ ...about, known: null }} fp={c.open_jobs[0] ?? ""} country={c.countries[0] ?? ""} companyPage={false} />}
      {reviews && <ReviewsPanel data={reviews} fp={c.open_jobs[0] ?? ""} country={c.countries[0] ?? ""} />}
    </section>
  );
}

function JobList({ jobs }: { jobs: Job[] }) {
  return (
    <ul className="divide-y divide-border">
      {jobs.map((j) => (
        <li key={j.fingerprint} className="flex items-center gap-3 py-2">
          <div className="scale-75"><FitBadge score={j.fit?.score} /></div>
          <div className="min-w-0 flex-1 text-sm">
            <Link href={`/jobs/${j.fingerprint}`} className="font-medium hover:text-accent">{j.title}</Link>
            <div className="text-xs text-fg-muted">{j.city ? `${j.city}, ` : ""}{j.country} · {j.level} · {since(j.posted_at ?? j.first_seen)}</div>
            <div className="text-xs"><SalaryText job={j} /></div>
          </div>
          {j.application_status && <StatusPill status={j.application_status} />}
        </li>
      ))}
    </ul>
  );
}
