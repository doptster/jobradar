import Link from "next/link";
import { notFound } from "next/navigation";
import { MockInterview } from "@/components/MockInterview";
import { maybe, type Application, type LLMStatus, type MockSession } from "@/lib/api";

export default async function MockPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const a = await maybe<Application>(`/applications/${id}`);
  if (!a) notFound();
  const [session, llm] = await Promise.all([
    maybe<MockSession>(`/prep/mock/${id}`).catch(() => null),
    maybe<LLMStatus>("/llm/status").catch(() => null),
  ]);
  return (
    <section className="max-w-3xl space-y-4">
      <Link href={`/prep?app=${id}`} className="text-sm text-accent">← Interview prep</Link>
      <div>
        <h1 className="text-2xl font-semibold">Mock interview</h1>
        <p className="mt-1 text-sm text-fg-muted">
          {a.job ? `${a.job.title} at ${a.job.company}. ` : ""}Five questions picked for this role: first what it asks for that your resume doesn&apos;t show yet, then your strengths. Type your answer as you&apos;d say it; each is graded on structure, specifics, whether it proves the point, and level.
        </p>
      </div>
      {!llm?.configured ? (
        <p className="rounded-lg border border-border bg-surface p-4 text-sm">
          Grading needs an LLM key. Add <code>ANTHROPIC_API_KEY</code> to <code>.env</code> on the server and restart JobRadar; nothing else is needed.
        </p>
      ) : (
        <MockInterview appId={id} initial={session} />
      )}
    </section>
  );
}
