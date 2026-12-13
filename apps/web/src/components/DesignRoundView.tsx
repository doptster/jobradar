import type { DesignOut } from "@/lib/api";
import { FollowUps } from "./MockInterview";

const tone = (n: number) => (n >= 4 ? "bg-good" : n === 3 ? "bg-ok" : "bg-red-500");

/** A system design round run in Claude Desktop (the "System design round" shortcut):
 * the task, each stage's score, time and feedback, and what a strong answer covers. */
export function DesignRoundView({ data }: { data: DesignOut }) {
  const { round: d, summary: s } = data;
  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface p-4 text-sm">
      <div>
        <h2 className="text-lg font-semibold">System design round: {d.title}</h2>
        <p className="mt-1 text-fg-muted">{d.prompt}</p>
        <p className="mt-1 text-xs text-fg-muted">
          {s.average != null ? `Average ${s.average.toFixed(1)} / 5 · ` : ""}{s.graded} of {s.of} stages done
          {s.weakest.length > 0 && ` · weakest: ${s.weakest.join(", ")}`}
          {s.over_time.length > 0 && ` · over time: ${s.over_time.join(", ")}`}
        </p>
      </div>
      <ol className="space-y-2">
        {d.stages.map((st, i) => {
          const g = d.grades[String(i)];
          return (
            <li key={st.key} className="rounded-md border border-border p-3">
              <details>
                <summary className="flex cursor-pointer flex-wrap items-center gap-2">
                  <span className={`rounded px-2 py-0.5 text-xs font-semibold ${g ? `${tone(g.score)} text-white` : "border border-border"}`}>{g ? `${g.score} / 5` : "—"}</span>
                  <span className="font-medium">{st.name}</span>
                  <span className="text-xs text-fg-muted">{g?.minutes != null ? `${g.minutes} min of ${st.minutes}` : `${st.minutes} min`}</span>
                </summary>
                <div className="mt-2 space-y-2">
                  <p className="text-fg-muted">{st.ask}</p>
                  {g ? (
                    <>
                      <p className="whitespace-pre-wrap rounded-md bg-surface-2 p-2">{g.answer}</p>
                      <FollowUps items={g.follow_ups} />
                      <div className="grid gap-2 sm:grid-cols-2">
                        <div><h3 className="font-medium">What worked</h3><ul className="list-disc pl-5">{g.worked.map((w) => <li key={w}>{w}</li>)}</ul></div>
                        <div><h3 className="font-medium">What&apos;s missing</h3><ul className="list-disc pl-5">{g.missing.map((w) => <li key={w}>{w}</li>)}</ul></div>
                      </div>
                      <div><h3 className="font-medium">A strong answer covers</h3><ul className="list-disc pl-5 text-fg-muted">{st.covers.map((c) => <li key={c}>{c}</li>)}</ul></div>
                    </>
                  ) : (
                    <p className="text-fg-muted">Not answered yet.</p>
                  )}
                </div>
              </details>
            </li>
          );
        })}
      </ol>
      {s.graded === s.of && (
        <div><h3 className="font-medium">Parts of a strong design</h3><ul className="list-disc pl-5 text-fg-muted">{d.outline.map((c) => <li key={c}>{c}</li>)}</ul></div>
      )}
    </div>
  );
}
