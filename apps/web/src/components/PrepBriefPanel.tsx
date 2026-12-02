import Link from "next/link";
import type { PrepBrief } from "@/lib/api";

const CAT: Record<string, string> = { dsa: "Coding", system_design: "System design", behavioural: "Behavioural", leadership: "Leadership" };

/** "How to prepare for this interview", read from this job's description and your resume. */
export function PrepBriefPanel({ brief, tracked }: { brief: PrepBrief; tracked: boolean }) {
  return (
    <section className="mt-4 rounded-lg border border-border bg-surface p-4">
      <h2 className="font-medium">How to prepare for this interview</h2>
      <p className="mt-1 text-sm text-fg-muted"><b className="text-fg">{brief.loop}.</b> {brief.rounds}</p>
      <div className="mt-3 flex h-2 overflow-hidden rounded-full" role="img" aria-label={Object.entries(brief.mix).map(([k, v]) => `${CAT[k]} ${Math.round(v * 100)}%`).join(", ")}>
        {Object.entries(brief.mix).map(([k, v], i) => (
          <span key={k} style={{ width: `${v * 100}%` }} className={["bg-accent", "bg-good", "bg-ok", "bg-fg-muted"][i]} />
        ))}
      </div>
      <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-fg-muted">
        {Object.entries(brief.mix).map(([k, v], i) => (
          <span key={k}><span className={`mr-1 inline-block h-2 w-2 rounded-full ${["bg-accent", "bg-good", "bg-ok", "bg-fg-muted"][i]}`} />{CAT[k]} {Math.round(v * 100)}%</span>
        ))}
        <span>of your prep time</span>
      </p>

      {brief.focus.length > 0 && (
        <>
          <h3 className="mt-4 text-sm font-medium">What this job is about, so prepare</h3>
          <ul className="mt-1 space-y-3">
            {brief.focus.map((f) => (
              <li key={f.label} className="text-sm">
                <b>{f.label}</b>
                {f.why && <span className="block text-xs text-fg-muted">The job says: “{f.why}”</span>}
                <ul className="mt-1 list-disc pl-5">{f.prepare.map((x) => <li key={x}>{x}</li>)}</ul>
              </li>
            ))}
          </ul>
        </>
      )}

      {brief.stories.length > 0 && (
        <>
          <h3 className="mt-4 text-sm font-medium">Stories to have ready <span className="font-normal text-fg-muted">(the job asks; your resume doesn&apos;t show it yet)</span></h3>
          <ul className="mt-1 list-disc pl-5 text-sm">{brief.stories.map((x) => <li key={x}>{x}</li>)}</ul>
        </>
      )}
      {brief.brush_up.length > 0 && (
        <p className="mt-3 text-sm"><b>Brush up on:</b> <span className="text-fg-muted">{brief.brush_up.join(", ")}</span></p>
      )}

      <h3 className="mt-4 text-sm font-medium">Practice</h3>
      <ul className="mt-1 grid gap-1 text-sm sm:grid-cols-2">
        {brief.practice.map((p) => (
          <li key={p.id}><a href={p.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">{p.title}</a> <span className="text-xs text-fg-muted">{CAT[p.category]} · {p.minutes} min</span></li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-fg-muted">
        {tracked ? "When you move this job to Interviewing, " : "Save it to the tracker; when it reaches Interviewing, "}
        JobRadar builds a dated 2-week plan from this, with likely questions and a company dossier. <Link className="text-accent" href="/prep">Interview prep →</Link>
      </p>
    </section>
  );
}
