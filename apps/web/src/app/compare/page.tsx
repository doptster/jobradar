import Link from "next/link";
import { FitBadge } from "@/components/FitBadge";
import { FitRadar, LegendShape } from "@/components/FitRadar";
import { GhostBadge } from "@/components/GhostBadge";
import { SalaryText } from "@/components/SalaryText";
import { StatusPill } from "@/components/StatusPill";
import { UrgencyBadge } from "@/components/UrgencyBadge";
import { companyHref, maybe, since, type Job } from "@/lib/api";

const PARTS: [string, string][] = [["level", "Level"], ["skills", "Skills"], ["experience", "Experience"], ["salary", "Salary"], ["responsibilities", "Responsibilities"], ["nature", "Role nature"], ["domain", "Domain"]];
const nice = (s: string | null | undefined) => (s ? s.replace(/_/g, " ") : "—");
const mid = (j: Job) => { const s = j.salary ?? j.salary_estimate; return s ? ((s.min ?? s.max ?? 0) + (s.max ?? s.min ?? 0)) / 2 : null; };

export default async function ComparePage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const all = [sp.fp ?? []].flat().filter(Boolean);
  const fps = [...new Set(all)].slice(0, 3);
  const jobs = (await Promise.all(fps.map((fp) => maybe<Job>(`/jobs/${encodeURIComponent(fp)}`).catch(() => null)))).filter((j): j is Job => !!j);
  if (jobs.length < 2) {
    return (
      <section className="max-w-xl">
        <h1 className="text-2xl font-semibold">Compare jobs</h1>
        <p className="mt-2 text-sm text-fg-muted">Tick 2 or 3 jobs on the <Link href="/" className="text-accent">Jobs</Link> page, then press <b>Compare ticked jobs</b>.</p>
      </section>
    );
  }
  const best = (vals: (number | null | undefined)[]) => { const m = Math.max(...vals.map((v) => v ?? -Infinity)); return vals.map((v) => v != null && v === m && vals.filter((x) => x === m).length === 1); };
  const fitBest = best(jobs.map((j) => j.fit?.score));
  const payBest = best(jobs.map(mid));
  const chanceBest = best(jobs.map((j) => j.fit?.chance));
  const good = "bg-good/10 font-medium";
  const rows: [string, (j: Job, i: number) => React.ReactNode, string?][] = [
    ["Fit", (j, i) => <span className={fitBest[i] ? good : ""}>{j.fit ? Math.round(j.fit.score) : "—"}</span>],
    ...PARTS.map(([k, label]): [string, (j: Job) => React.ReactNode, string] => [label, (j) => (j.fit?.components[k] != null ? Math.round(j.fit.components[k] * 100) : "—"), "pl-6 text-fg-muted"]),
    ["Pay a month", (j, i) => <span className={payBest[i] ? good : ""}><SalaryText job={j} /></span>],
    ["Interview chance", (j, i) => <span className={chanceBest[i] ? good : ""}>{j.fit?.chance != null ? `~${Math.round(j.fit.chance * 100)}%` : "—"}</span>],
    ["Where", (j) => <>{j.location ?? j.country}{j.work_mode !== "unknown" ? ` · ${j.work_mode}` : ""}</>],
    ["Level · specialty", (j) => `${nice(j.level)} · ${nice(j.fit?.specialty)}`],
    ["Role nature", (j) => (j.fit?.role ? `~${Math.round(j.fit.role.jd_mgmt * 100)}% managing (your resume ~${Math.round(j.fit.role.resume_mgmt * 100)}%)` : "—")],
    ["Field", (j) => (j.fit?.role?.jd_domains.length ? j.fit.role.jd_domains.map(nice).join(", ") : "—")],
    ["Resume covers", (j) => (j.fit ? `${j.fit.matched.length} of ${j.fit.matched.length + j.fit.gaps.length} requirements` : "—")],
    ["Work visa", (j) => j.fit?.work_auth?.label ?? "No limit stated"],
    ["Dealbreakers", (j) => (j.fit?.dealbreakers?.length ? j.fit.dealbreakers.map((d) => d.label).join(", ") : "None found")],
    ["Signals", (j) => (j.urgency || j.ghost ? <span className="flex flex-wrap gap-1"><UrgencyBadge u={j.urgency} /><GhostBadge g={j.ghost} long /></span> : "—")],
    ["Posted", (j) => since(j.posted_at ?? j.first_seen)],
    ["Your status", (j) => (j.application_status ? <StatusPill status={j.application_status} /> : "Not tracked")],
  ];
  return (
    <section>
      <Link href="/" className="text-sm text-fg-muted hover:text-fg">← Jobs</Link>
      <h1 className="mt-2 text-2xl font-semibold">Compare jobs</h1>
      <p className="mt-1 text-sm text-fg-muted">The best fit, pay and interview chance are highlighted. Pay in each job&apos;s own currency first; estimates are marked.{all.length > 3 ? " Only the first 3 ticked jobs are shown." : ""}</p>
      <div className="mt-4 rounded-lg border border-border bg-surface p-4" id="compare-radar">
        <h2 className="font-medium">Fit parts at a glance</h2>
        <p className="mt-1 text-sm text-fg-muted">Further out is a better match (outer ring = 100). Hover a point for its value; exact numbers are in the table below.</p>
        <div className="mt-3 flex flex-wrap items-center gap-x-8 gap-y-3">
          <FitRadar axes={PARTS.map(([, l]) => l)} series={jobs.map((j) => ({ name: `${j.title} (${j.company})`, values: PARTS.map(([k]) => j.fit?.components[k]) }))} />
          <ul className="min-w-0 flex-1 space-y-2 text-sm" aria-label="Legend">
            {jobs.map((j, i) => (
              <li key={j.fingerprint} className="flex items-start gap-2">
                <span className="mt-1"><LegendShape i={i} /></span>
                <span className="min-w-0"><span className="font-medium">{j.title}</span> <span className="text-fg-muted">· {j.company} · fit {j.fit ? Math.round(j.fit.score) : "—"}</span></span>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className="mt-4 overflow-x-auto rounded-lg border border-border bg-surface">
        <table className="w-full min-w-[640px] text-sm" id="compare-table">
          <thead>
            <tr className="border-b border-border">
              <th className="w-40 p-3 text-left font-normal text-fg-muted" />
              {jobs.map((j) => (
                <th key={j.fingerprint} className="p-3 text-left align-top font-normal">
                  <div className="flex gap-2">
                    <FitBadge score={j.fit?.score} />
                    <div className="min-w-0">
                      <Link href={`/jobs/${j.fingerprint}`} className="font-medium hover:text-accent">{j.title}</Link>
                      <p className="text-fg-muted"><Link href={companyHref(j.company)} className="hover:text-accent">{j.company}</Link></p>
                    </div>
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, cell, cls]) => (
              <tr key={label} className="border-b border-border last:border-0">
                <th scope="row" className={`p-3 text-left align-top font-normal text-fg-muted ${cls ?? ""}`}>{label}</th>
                {jobs.map((j, i) => <td key={j.fingerprint} className="p-3 align-top">{cell(j, i)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
