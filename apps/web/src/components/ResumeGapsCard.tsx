import Link from "next/link";

export type ResumeGaps = {
  jobs: number;
  rows: { kind: "responsibility" | "skill"; label: string; count: number; of: number; example: string; resume_line: string | null; suggestion: string }[];
};

/** Across your top matches: what they keep asking for that your resume doesn't show. */
export function ResumeGapsCard({ gaps }: { gaps: ResumeGaps }) {
  const resp = gaps.rows.filter((r) => r.kind === "responsibility"), skills = gaps.rows.filter((r) => r.kind === "skill");
  const Row = ({ r }: { r: ResumeGaps["rows"][number] }) => (
    <li className="py-2">
      <div className="flex items-baseline justify-between gap-3">
        <span className="font-medium">{r.label}</span>
        <span className="shrink-0 text-xs tabular-nums text-fg-muted">{r.count} of {r.of} jobs</span>
      </div>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-2"><div className="h-full bg-accent" style={{ width: `${(r.count / Math.max(1, r.of)) * 100}%` }} /></div>
      <p className="mt-1 text-xs text-fg-muted">{r.kind === "responsibility" ? <>e.g. “{r.example}”</> : <>e.g. {r.example}</>}</p>
      <p className="mt-1 text-sm">{r.suggestion}{r.resume_line && <span className="block text-xs text-fg-muted">Your line: “{r.resume_line}”</span>}</p>
    </li>
  );
  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <h2 className="font-medium">What your top jobs ask for that your resume doesn&apos;t show</h2>
      <p className="mb-2 text-xs text-fg-muted">Across your {gaps.jobs} best matches. Only add what&apos;s true; the <Link className="text-accent" href="/resume">Resume</Link> page can tailor it per job.</p>
      {gaps.rows.length === 0 && <p className="text-sm text-fg-muted">Nothing stands out: your resume covers what your top jobs ask for.</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        {resp.length > 0 && <div><h3 className="text-sm font-medium">Responsibilities</h3><ul className="divide-y divide-border">{resp.map((r) => <Row key={r.label} r={r} />)}</ul></div>}
        {skills.length > 0 && <div><h3 className="text-sm font-medium">Skills</h3><ul className="divide-y divide-border">{skills.map((r) => <Row key={r.label} r={r} />)}</ul></div>}
      </div>
    </section>
  );
}
