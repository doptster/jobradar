import Link from "next/link";
import { addSearchTitle } from "@/lib/actions";
import { companyHref, type SimilarCompany, type TitleSuggestion } from "@/lib/api";

/** Titles and companies like the jobs you saved or applied to. */
export function DiscoverCard({ titles, companies }: { titles: TitleSuggestion[]; companies: SimilarCompany[] }) {
  return (
    <div className="space-y-4 rounded-lg border border-border bg-surface p-4" id="discover">
      <div>
        <h2 className="font-semibold">More like the jobs you saved</h2>
        <p className="text-xs text-fg-muted">Learned from the jobs on your tracker. Nothing changes until you add something.</p>
      </div>
      <div>
        <h3 className="text-sm font-medium">Titles to add to your search</h3>
        {titles.length === 0 ? (
          <p className="text-sm text-fg-muted">None yet. A title shows here once 2 jobs you saved have it and your search doesn&apos;t cover it.</p>
        ) : (
          <ul className="mt-1 space-y-1.5">
            {titles.map((t) => (
              <li key={t.title} className="flex flex-wrap items-center gap-2 text-sm" data-title-suggestion>
                <b>{t.title}</b>
                <span className="text-fg-muted">{t.count} saved jobs · {t.companies.join(", ")}</span>
                <form action={addSearchTitle}>
                  <input type="hidden" name="title" value={t.title} />
                  <button className="rounded-md border border-border px-2 py-0.5 text-xs hover:bg-surface-2">Add to search titles</button>
                </form>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <h3 className="text-sm font-medium">Companies like the ones you saved</h3>
        {companies.length === 0 ? (
          <p className="text-sm text-fg-muted">None yet. Save a few jobs and JobRadar ranks companies you don&apos;t watch by how alike their jobs are.</p>
        ) : (
          <ul className="mt-1 divide-y divide-border">
            {companies.map((c) => (
              <li key={c.key} className="py-1.5 text-sm" data-similar-company>
                <Link href={companyHref(c.name)} className="font-medium text-accent hover:underline">{c.name}</Link>
                <span className="text-fg-muted"> · {c.open_jobs} open · {c.countries.join("·")}</span>
                <span className="block text-xs text-fg-muted">{c.reasons.join("; ")}</span>
              </li>
            ))}
          </ul>
        )}
        {companies.length > 0 && <p className="mt-1 text-xs text-fg-muted">Open a company to watch its job board, if JobRadar can find one.</p>}
      </div>
    </div>
  );
}
