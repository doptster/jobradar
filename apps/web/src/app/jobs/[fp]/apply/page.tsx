import Link from "next/link";
import { notFound } from "next/navigation";
import { CopyButton } from "@/components/CopyButton";
import { acceptSuggestions, buildApplyPack, tailorJob } from "@/lib/actions";
import { api, maybe, type ApplyPack, type Job, type LLMStatus, type Resume, type Tailoring } from "@/lib/api";

export default async function ApplyPage({ params }: { params: Promise<{ fp: string }> }) {
  const { fp } = await params;
  let job: Job;
  try {
    job = await api<Job>(`/jobs/${fp}`);
  } catch {
    notFound();
  }
  const [resume, tailoring, pack, llm] = await Promise.all([
    maybe<Resume>("/resume"), maybe<Tailoring>(`/jobs/${fp}/tailor`),
    maybe<ApplyPack>(`/jobs/${fp}/apply-pack`), maybe<LLMStatus>("/llm/status"),
  ]);

  return (
    <article className="max-w-3xl space-y-6">
      <div>
        <Link href={`/jobs/${fp}`} className="text-sm text-fg-muted hover:text-fg">← {job.title}</Link>
        <h1 className="mt-2 text-2xl font-semibold">Tailor & apply</h1>
        <p className="text-sm text-fg-muted">{job.title} · {job.company}. You review everything, and you submit on the company&apos;s site.</p>
      </div>

      {!resume ? (
        <p className="rounded-md border border-border bg-surface p-4 text-sm">Upload your resume on the <Link className="text-accent" href="/resume">Resume page</Link> first.</p>
      ) : (
        <>
          <section className="rounded-lg border border-border bg-surface p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-medium">1. Tailor your resume</h2>
              <form action={tailorJob}>
                <input type="hidden" name="fp" value={fp} />
                <button className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white">{tailoring ? "Re-run" : "Analyse"}</button>
              </form>
            </div>
            {!llm?.configured && <p className="mt-2 text-xs text-fg-muted">No LLM configured: you get keyword coverage only.</p>}
            {tailoring && (
              <div className="mt-3 space-y-3 text-sm">
                <p>
                  Keyword coverage <b>{Math.round(tailoring.coverage * 100)}%</b>.
                  {tailoring.keywords_missing.length > 0 && <> Not in your resume: {tailoring.keywords_missing.join(", ")}. Only add these if they&apos;re true.</>}
                </p>
                {tailoring.suggestions.length > 0 && (
                  <form action={acceptSuggestions} className="space-y-2">
                    <input type="hidden" name="fp" value={fp} />
                    {tailoring.suggestions.map((s, i) => (
                      <label key={i} className="block rounded-md border border-border p-3">
                        <div className="flex items-start gap-2">
                          <input type="checkbox" name="accept" value={i} defaultChecked={s.new_claims.length === 0} className="mt-1" />
                          <div className="min-w-0 flex-1">
                            <p className="text-xs text-fg-muted">{s.section} · {s.reason}</p>
                            <p className="mt-1 text-fg-muted line-through">{s.original}</p>
                            <p className="mt-1">{s.suggested}</p>
                            {s.new_claims.length > 0 && (
                              <p className="mt-1 text-xs text-red-500">⚠ Not found in your resume: {s.new_claims.join(", ")}. Unchecked by default.</p>
                            )}
                          </div>
                        </div>
                      </label>
                    ))}
                    <div className="flex flex-wrap gap-2">
                      <button className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2">Save tailored resume</button>
                      <a href={`/print/jobs/${fp}`} target="_blank" className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2">Open / print PDF ↗</a>
                    </div>
                  </form>
                )}
              </div>
            )}
          </section>

          <section className="rounded-lg border border-border bg-surface p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-medium">2. Apply pack</h2>
              <form action={buildApplyPack}>
                <input type="hidden" name="fp" value={fp} />
                <button className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white">{pack ? "Regenerate" : "Generate"}</button>
              </form>
            </div>
            {pack && (
              <div className="mt-3 space-y-4 text-sm">
                {pack.cover_letter && (
                  <div>
                    <div className="flex items-center justify-between"><h3 className="font-medium">Cover letter</h3><CopyButton text={pack.cover_letter} /></div>
                    <p className="mt-1 whitespace-pre-line rounded-md bg-bg p-3">{pack.cover_letter}</p>
                  </div>
                )}
                <div className="space-y-2">
                  {pack.answers.map((a) => (
                    <div key={a.question} className="rounded-md border border-border p-3">
                      <div className="flex items-center justify-between gap-2">
                        <p className="font-medium">{a.question}</p>
                        <span className="flex items-center gap-2 text-xs text-fg-muted">{a.needs_review ? "review" : a.source}<CopyButton text={a.answer} /></span>
                      </div>
                      <p className="mt-1">{a.answer}</p>
                    </div>
                  ))}
                </div>
                <ol className="list-decimal space-y-1 pl-5">
                  {pack.checklist.map((c) => <li key={c}>{c}</li>)}
                </ol>
                <a href={pack.apply_url} target="_blank" rel="noreferrer" className="inline-block rounded-md bg-accent px-4 py-2 font-medium text-white">Open application page ↗</a>
              </div>
            )}
          </section>
        </>
      )}
    </article>
  );
}
