import { ResumeGapsCard, type ResumeGaps } from "@/components/ResumeGapsCard";
import { UploadResume } from "@/components/UploadResume";
import { maybe, type LLMStatus, type Resume } from "@/lib/api";

export default async function ResumePage() {
  const [resume, llm, gaps] = await Promise.all([
    maybe<Resume>("/resume").catch(() => null),
    maybe<LLMStatus>("/llm/status").catch(() => null),
    maybe<ResumeGaps>("/analytics/resume-gaps").catch(() => null),
  ]);
  return (
    <section className="max-w-3xl">
      <h1 className="text-2xl font-semibold">Resume</h1>
      <p className="mt-1 text-sm text-fg-muted">
        Upload your resume as a PDF. JobRadar reads it to improve fit scores, then tailors it per job, using only what it says.
      </p>
      {llm && !llm.configured && (
        <p className="mt-3 rounded-md border border-border bg-surface-2 p-3 text-sm">
          No LLM key is set ({llm.provider}). Parsing and keyword checks work. To get tailoring suggestions and cover letters,
          add <code>ANTHROPIC_API_KEY</code> to <code>.env</code>, or point <code>llm.provider</code> at a local Ollama.
        </p>
      )}
      <div className="mt-4"><UploadResume hasResume={!!resume} /></div>

      {resume && (
        <div className="mt-6 space-y-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h2 className="text-xl font-semibold">{resume.name || "Unnamed"}</h2>
              <p className="text-fg-muted">{resume.headline}</p>
            </div>
            <a href="/print/resume" target="_blank" className="text-sm text-accent">Open print version ↗</a>
          </div>
          {resume.summary && <p className="text-sm">{resume.summary}</p>}
          {resume.skills.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {resume.skills.map((s) => <span key={s} className="rounded-full bg-surface-2 px-2.5 py-0.5 text-xs">{s}</span>)}
            </div>
          )}
          {resume.experience.map((r, i) => (
            <div key={i} className="rounded-lg border border-border bg-surface p-4 text-sm">
              <div className="flex flex-wrap justify-between gap-2">
                <b>{r.title}{r.company && `, ${r.company}`}</b>
                <span className="text-fg-muted">{[r.start, r.end].filter(Boolean).join(" – ")}</span>
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-5">{r.bullets.map((b, j) => <li key={j}>{b}</li>)}</ul>
            </div>
          ))}
          {resume.experience.length === 0 && (
            <p className="text-sm text-fg-muted">No experience entries were detected. Add an LLM key and re-upload to get structured parsing.</p>
          )}
        </div>
      )}
      {gaps && gaps.jobs > 0 && <div className="mt-6"><ResumeGapsCard gaps={gaps} /></div>}
    </section>
  );
}
