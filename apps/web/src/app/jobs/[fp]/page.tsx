import { UrgencyBadge } from "@/components/UrgencyBadge";
import Link from "next/link";
import { notFound } from "next/navigation";
import { FitBadge } from "@/components/FitBadge";
import { SalaryText } from "@/components/SalaryText";
import { StatusPill } from "@/components/StatusPill";
import { Chance } from "@/components/Chance";
import { WorkAuthBadge } from "@/components/WorkAuthBadge";
import { trackJob } from "@/lib/actions";
import { NotForMe, NotForMeBanner } from "@/components/NotForMe";
import { GhostBadge } from "@/components/GhostBadge";
import { api, maybe, since, type CallPrep, type CompanyAbout, type CompanyReviews, type DeepCompare, type Diagnosis, type FeedbackSummary, type JobFeedback, type Job, type LLMStatus, type OutreachKindInfo, type PrepBrief, companyHref } from "@/lib/api";
import { RoleMatchPanel } from "@/components/RoleMatchPanel";
import { PrepBriefPanel } from "@/components/PrepBriefPanel";
import { ReviewsPanel } from "@/components/ReviewsPanel";
import { AboutCompanyPanel } from "@/components/AboutCompanyPanel";
import { DiagnosisPanel } from "@/components/DiagnosisPanel";
import { SalaryEditor } from "@/components/SalaryEditor";
import { CallPrepPanel } from "@/components/CallPrepPanel";
import { OutreachPanel } from "@/components/OutreachPanel";

type ChanceInfo = { probability: number; model: string; trained_on: number };

const LABELS: Record<string, string> = { level: "Level", skills: "Skills", experience: "Experience", salary: "Salary", location: "Location", recency: "Recency", responsibilities: "Responsibilities", nature: "Role nature", domain: "Domain", wording: "Wording", specialty: "Specialty", learned: "Your picks" };

export default async function JobPage({ params }: { params: Promise<{ fp: string }> }) {
  const { fp } = await params;
  let job: Job;
  try {
    job = await api<Job>(`/jobs/${fp}`);
  } catch {
    notFound();
  }
  const [chance, deep, llm] = await Promise.all([
    maybe<ChanceInfo>(`/analytics/response/${fp}`).catch(() => null),
    maybe<DeepCompare>(`/jobs/${fp}/deep-compare`).catch(() => null),
    maybe<LLMStatus>("/llm/status").catch(() => null),
  ]);
  const manual = job.sources.some((s) => s.startsWith("manual:"));
  const diagnosis = manual ? await maybe<Diagnosis>(`/jobs/${fp}/diagnosis`).catch(() => null) : null;
  const callPrep = await maybe<CallPrep>(`/prep/call/${fp}`).catch(() => null);
  const [brief, about, reviews, outreachKinds] = await Promise.all([
    maybe<PrepBrief>(`/prep/brief/${fp}`).catch(() => null),
    maybe<CompanyAbout>(`/prep/about?${new URLSearchParams({ company: job.company, fp })}`).catch(() => null),
    maybe<CompanyReviews>(`/prep/reviews?company=${encodeURIComponent(job.company)}`).catch(() => null),
    api<OutreachKindInfo[]>("/outreach/kinds").catch(() => [] as OutreachKindInfo[]),
  ]);
  const [fb, fbSum] = await Promise.all([
    maybe<JobFeedback>(`/jobs/${fp}/feedback`).catch(() => null),
    maybe<FeedbackSummary>("/feedback").catch(() => null),
  ]);
  const reasons = fbSum?.reasons ?? {};
  return (
    <article className="max-w-3xl">
      <Link href="/" className="text-sm text-fg-muted hover:text-fg">← Jobs</Link>
      <header className="mt-3 flex gap-4">
        <FitBadge score={job.fit?.score} />
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold">{job.title}</h1>
          <p className="text-fg-muted">
            <Link href={companyHref(job.company)} className="hover:text-accent">{job.company}</Link> · {job.location ?? job.country} · {job.level} · posted {since(job.posted_at ?? job.first_seen)}
          </p>
          <p className="mt-1"><SalaryText job={job} detail />{manual && <SalaryEditor job={job} />}</p>
          {job.ghost && <p className="mt-1 text-sm" id="ghost-line"><GhostBadge g={job.ghost} /> <span className="text-fg-muted">Signs it may not be active: {job.ghost.reasons.join("; ")}. Check it&apos;s still open before you spend time on it.</span></p>}
          {job.urgency && <p className="mt-1 text-sm"><UrgencyBadge u={job.urgency} /> <span className="text-fg-muted">It may be hard to fill: ask why on the call. It also gives you room on salary.</span></p>}
          {job.fit?.work_auth && (
            <p className="mt-2 text-sm"><WorkAuthBadge wa={job.fit.work_auth} country={job.country} /> <span className="text-fg-muted">The job says: “{job.fit.work_auth.quote}”</span></p>
          )}
          {job.fit?.dealbreakers?.map((d) => (
            <p key={d.key} className="mt-1 text-sm" data-dealbreaker={d.key}><span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs font-medium">{d.label}</span> <span className="text-fg-muted">“{d.quote}”</span></p>
          ))}
          {job.fit?.hidden && !fb?.feedback && <p className="mt-1 text-sm text-fg-muted">Hidden from your list: {job.fit.hidden}. <a className="text-accent" href="/tuning">Change in Tuning</a></p>}
          <p className="mt-1 text-sm text-fg-muted"><Chance fit={job.fit} long />{chance && !chance.model.startsWith("heuristic") && ` · learned from your ${chance.trained_on} outcomes`}</p>
        </div>
      </header>
      <NotForMeBanner fp={job.fingerprint} fb={fb?.feedback ?? null} reasons={reasons} />
      {diagnosis && <DiagnosisPanel d={diagnosis} fp={job.fingerprint} />}

      <div className="mt-4 flex flex-wrap gap-2">
        <Link href={`/jobs/${job.fingerprint}/apply`} className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white">Tailor & apply</Link>
        <a href={job.url} target="_blank" rel="noreferrer" className="rounded-md border border-border px-4 py-2 text-sm hover:bg-surface-2">Open job posting ↗</a>
        {job.application_status ? (
          <Link href="/tracker" className="flex items-center gap-2 rounded-md border border-border px-3 py-2 text-sm">Tracking: <StatusPill status={job.application_status} /></Link>
        ) : (
          <form action={trackJob}>
            <input type="hidden" name="fingerprint" value={job.fingerprint} />
            <button className="rounded-md border border-border px-4 py-2 text-sm hover:bg-surface-2">Save to tracker</button>
          </form>
        )}
        {!job.application_status && !fb?.feedback && Object.keys(reasons).length > 0 && <NotForMe fp={job.fingerprint} reasons={reasons} />}
      </div>

      {job.fit && (
        <section className="mt-6 rounded-lg border border-border bg-surface p-4">
          <h2 className="font-medium">Why this score</h2>
          <dl className="mt-3 space-y-2">
            {Object.entries(job.fit.components).map(([k, v]) => (
              <div key={k} className="flex items-center gap-3 text-sm">
                <dt className="w-20 text-fg-muted">{LABELS[k] ?? k}</dt>
                <dd className="h-2 flex-1 overflow-hidden rounded-full bg-surface-2">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${Math.round(v * 100)}%` }} />
                </dd>
                <span className="w-10 text-right tabular-nums">{Math.round(v * 100)}</span>
              </div>
            ))}
          </dl>
          <ul className="mt-3 list-disc pl-5 text-sm text-fg-muted">
            {job.fit.reasons.map((r) => <li key={r}>{r}</li>)}
          </ul>
          <p className="mt-2 text-xs text-fg-muted">Scored by {job.fit.impl}</p>
        </section>
      )}

      {job.fit?.role && <RoleMatchPanel fp={job.fingerprint} role={job.fit.role} deep={deep} llm={!!llm?.configured} />}

      {job.fit && (job.fit.matched.length > 0 || job.fit.gaps.length > 0) && (
        <section className="mt-4 rounded-lg border border-border bg-surface p-4">
          <h2 className="font-medium">Skills: your resume vs this job</h2>
          <div className="mt-2 grid gap-3 sm:grid-cols-2">
            <div>
              <p className="text-xs font-medium text-good">Covered by your resume ({job.fit.matched.length})</p>
              <div className="mt-1 flex flex-wrap gap-1.5">{job.fit.matched.map((m) => <span key={m} className="rounded-full bg-good/15 px-2.5 py-0.5 text-xs">{m}</span>)}</div>
            </div>
            <div>
              <p className="text-xs font-medium text-red-500">Not shown in your resume ({job.fit.gaps.length})</p>
              <div className="mt-1 flex flex-wrap gap-1.5">{job.fit.gaps.map((g) => <span key={g} className="rounded-full bg-red-500/10 px-2.5 py-0.5 text-xs">{g}</span>)}</div>
            </div>
          </div>
          {job.fit.gaps.length > 0 && <p className="mt-2 text-xs text-fg-muted">If you have this experience, say so in your resume: <Link href={`/jobs/${job.fingerprint}/apply`} className="text-accent">Tailor &amp; apply</Link> suggests where.</p>}
        </section>
      )}

      {job.skills.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-1.5">
          {job.skills.map((s) => <span key={s} className="rounded-full bg-surface-2 px-2.5 py-0.5 text-xs">{s}</span>)}
        </div>
      )}

      {callPrep && <CallPrepPanel fp={job.fingerprint} prep={callPrep} open={manual || callPrep.questions.some((q) => q.id === "client")} />}
      {outreachKinds.length > 0 && (
        <OutreachPanel fp={job.fingerprint} kinds={outreachKinds} llm={!!llm?.configured}
          initialKind={callPrep?.questions.some((q) => q.id === "client") ? "recruiter_reply" : job.application_status && job.application_status !== "saved" ? "follow_up" : "referral"} />
      )}
      {brief && <PrepBriefPanel brief={brief} tracked={!!job.application_status} />}
      {about && <AboutCompanyPanel data={about} fp={job.fingerprint} country={job.country} />}
      {reviews && !about?.recruiter && <ReviewsPanel data={reviews} fp={job.fingerprint} country={job.country} />}

      <section className="mt-6">
        <h2 className="font-medium">Description</h2>
        <div className="mt-2 whitespace-pre-line text-sm leading-relaxed">{job.description || "No description provided."}</div>
        <p className="mt-4 text-xs text-fg-muted">Sources: {job.sources.join(", ")}</p>
      </section>
    </article>
  );
}
