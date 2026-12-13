import Link from "next/link";
import { notFound } from "next/navigation";
import { DesignRoundView } from "@/components/DesignRoundView";
import { MockInterview } from "@/components/MockInterview";
import { maybe, type Application, type DesignOut, type LLMStatus, type MockSession } from "@/lib/api";

export default async function MockPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const a = await maybe<Application>(`/applications/${id}`);
  if (!a) notFound();
  const [session, llm, design] = await Promise.all([
    maybe<MockSession>(`/prep/mock/${id}`).catch(() => null),
    maybe<LLMStatus>("/llm/status").catch(() => null),
    maybe<DesignOut>(`/prep/design/${id}`).catch(() => null),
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
        <>
          <div className="rounded-lg border border-border bg-surface p-4 text-sm">
            <p>
              Practise in <b>Claude Desktop</b>, on your Claude plan: choose the <b>Mock interview</b> shortcut from the JobRadar connector (or ask Claude for a mock interview for{a.job ? ` ${a.job.title} at ${a.job.company}` : " this job"}). Claude asks the questions one at a time and grades each answer, and the results show up here.
            </p>
            <p className="mt-2 text-xs text-fg-muted">Or add <code>ANTHROPIC_API_KEY</code> to <code>.env</code> and restart JobRadar to answer and grade here.</p>
          </div>
          {session && <MockInterview appId={id} initial={session} readOnly />}
        </>
      ) : (
        <MockInterview appId={id} initial={session} />
      )}
      <Link href={`/prep/coding/${id}`} className="inline-block rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2">Coding round: two timed problems, tests in your browser →</Link>
      {design ? (
        <DesignRoundView data={design} />
      ) : (
        <p className="text-sm text-fg-muted">For a system design round set in this company&apos;s business, use the <b>System design round</b> shortcut in Claude Desktop; it shows up here. <b>Resume deep dive</b> grills you on the lines of your own resume.</p>
      )}
    </section>
  );
}
