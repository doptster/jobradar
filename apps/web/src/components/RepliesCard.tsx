import type { ReplyDimension } from "@/lib/api";

const pct = (x: number) => `${Math.round(x * 100)}%`;

/** "What gets replies": reply and interview rates by what you applied with. */
export function RepliesCard({ dims }: { dims: ReplyDimension[] }) {
  const shown = dims.filter((d) => d.groups.length > 0);
  if (!shown.length) return null;
  const first = shown.filter((d) => d.comparable);
  return (
    <section id="what-gets-replies" className="rounded-lg border border-border bg-surface p-4">
      <h3 className="font-medium">What gets replies</h3>
      <p className="mt-1 text-sm text-fg-muted">
        Recorded when an application reaches Applied: the resume version, whether it was tailored, a cover letter, the kind of role and where you found it. Groups are only compared once each has 5+ applications.
        {first.length === 0 && " Nothing is big enough to compare yet."}
      </p>
      <div className="mt-3 grid gap-4 md:grid-cols-2">
        {[...first, ...shown.filter((d) => !d.comparable)].map((d) => (
          <div key={d.key} className="min-w-0">
            <p className="text-sm font-medium">{d.label}</p>
            <table className="mt-1 w-full text-sm">
              <thead className="text-left text-xs text-fg-muted"><tr><th className="py-0.5 font-normal">Group</th><th className="text-right font-normal">Applied</th><th className="text-right font-normal">Replied</th><th className="text-right font-normal">Interview</th></tr></thead>
              <tbody className="divide-y divide-border">
                {d.groups.map((g) => (
                  <tr key={g.key} className={g.key.startsWith("unknown") ? "text-fg-muted" : ""}>
                    <td className="max-w-0 truncate py-1" title={g.key}>{g.key}</td>
                    <td className="text-right tabular-nums">{g.applied}</td>
                    <td className="text-right tabular-nums">{d.comparable ? pct(g.reply_rate) : g.replied}</td>
                    <td className="text-right tabular-nums">{d.comparable ? pct(g.interview_rate) : g.interviewed}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className={`mt-1 text-xs ${d.comparable ? "" : "text-fg-muted"}`}>{d.note}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
