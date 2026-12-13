import Link from "next/link";
import { notFound } from "next/navigation";
import { CodingRound } from "@/components/CodingRound";
import { maybe, type Application, type CodingRound as Round } from "@/lib/api";

export default async function CodingPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const a = await maybe<Application>(`/applications/${id}`);
  if (!a) notFound();
  const round = await maybe<Round>(`/prep/coding/${id}`).catch(() => null);
  return (
    <section className="max-w-4xl space-y-4">
      <Link href={`/prep/mock/${id}`} className="text-sm text-accent">← Mock interview</Link>
      <div>
        <h1 className="text-2xl font-semibold">Coding round</h1>
        <p className="mt-1 text-sm text-fg-muted">
          {a.job ? `${a.job.title} at ${a.job.company}. ` : ""}Two problems: one that fits this job, one general. Write JavaScript; the tests run in this browser, and the clock runs from when you first open a problem. Submit when you&apos;re done, then talk it through in Claude Desktop with the <b>Coding round</b> shortcut: Claude asks follow-ups and grades it.
        </p>
      </div>
      <CodingRound appId={id} initial={round} />
    </section>
  );
}
