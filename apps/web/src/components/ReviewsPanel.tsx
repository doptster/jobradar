import { searchReviews } from "@/lib/actions";
import type { CompanyReviews } from "@/lib/api";

/** What employees say: links to the review sites; a Claude web-search summary on request. */
export function ReviewsPanel({ data, fp, country }: { data: CompanyReviews; fp: string; country: string }) {
  const r = data.reviews;
  return (
    <section className="mt-4 rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-medium">What employees say about {data.company}</h2>
        <form action={searchReviews}>
          <input type="hidden" name="company" value={data.company} />
          <input type="hidden" name="country" value={country} />
          <input type="hidden" name="fp" value={fp} />
          <button disabled={!data.can_search} className="rounded-md border border-border px-3 py-1 text-sm hover:bg-surface-2 disabled:opacity-50">
            {r ? "Search again" : "Summarise reviews"}
          </button>
        </form>
      </div>
      {!r && (
        <p className="mt-1 text-sm text-fg-muted">
          {data.can_search
            ? "Claude searches review sites and forums, then summarises them with links. Takes about 30 seconds."
            : "Add a Claude API key to get a summary with sources. Until then, open the review sites below."}
        </p>
      )}
      {r && !r.found && <p className="mt-2 text-sm text-fg-muted">No employee reviews found online for this company (common for smaller firms). Try the links below.</p>}
      {r && r.found && (
        <div className="mt-2 space-y-2 text-sm">
          {r.ratings.length > 0 && <p className="flex flex-wrap gap-1.5">{r.ratings.map((x) => <span key={x} className="rounded-full bg-surface-2 px-2 py-0.5 text-xs">{x}</span>)}</p>}
          <p>{r.overall}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <div><h3 className="text-xs font-medium text-good">Good</h3><ul className="list-disc pl-5">{r.pros.map((x) => <li key={x}>{x}</li>)}</ul></div>
            <div><h3 className="text-xs font-medium text-red-500">Not so good</h3><ul className="list-disc pl-5">{r.cons.map((x) => <li key={x}>{x}</li>)}</ul></div>
          </div>
          {r.engineering && <p><b>Engineers say:</b> {r.engineering}</p>}
          <p className="text-xs text-fg-muted">Sources: {r.sources.map((s, i) => <span key={s.url}>{i > 0 && " · "}<a className="text-accent" href={s.url} target="_blank" rel="noreferrer">{s.title}</a></span>)}{data.at && ` · searched ${data.at.slice(0, 10)}`}</p>
        </div>
      )}
      <p className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-sm">
        <span className="text-fg-muted">Read them yourself:</span>
        {data.links.map((l) => <a key={l.site} className="text-accent hover:underline" href={l.url} target="_blank" rel="noreferrer">{l.site}</a>)}
      </p>
    </section>
  );
}
