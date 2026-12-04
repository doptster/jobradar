import Link from "next/link";
import { searchAbout } from "@/lib/actions";
import { companyHref, type CompanyAbout } from "@/lib/api";

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** About the company: what JobRadar already knows from its jobs, plus (with a Claude key) a
 *  web-search summary with sources, saved once per company. */
export function AboutCompanyPanel({ data, fp, country, companyPage = true }: { data: CompanyAbout; fp: string; country: string; companyPage?: boolean }) {
  const a = data.about, k = data.known;
  if (data.recruiter) {
    return (
      <section className="mt-4 rounded-lg border border-border bg-surface p-4" id="about-company">
        <h2 className="font-medium">About the company</h2>
        <p className="mt-1 text-sm text-fg-muted">A recruiter posted this for a client they don&apos;t name, so there&apos;s no company to look up yet. Ask who it is on the call (it&apos;s in the call prep above), then add the job again under the real name.</p>
      </section>
    );
  }
  const known: string[] = [];
  if (k) {
    known.push(`${plural(k.open_jobs, "open role")} in JobRadar${k.countries.length ? ` (${k.countries.join(", ")})` : ""}${k.closed ? `, ${k.closed} closed` : ""}`);
    if (k.domains.length) known.push(`works in ${k.domains.join(", ")}`);
    if (k.hard_to_fill) known.push(`${plural(k.hard_to_fill, "role")} reposted or open a long time`);
    for (const v of k.visa) known.push(`${v.label.toLowerCase()} on ${v.jobs} of ${k.visa_of} jobs`);
    if (k.applications) known.push(`you've applied to ${plural(k.applications, "role")} here`);
    known.push(k.watched ? "you watch its job board" : "its job board isn't on your watchlist");
  }
  return (
    <section className="mt-4 rounded-lg border border-border bg-surface p-4" id="about-company">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-medium">About {data.company}</h2>
        <form action={searchAbout}>
          <input type="hidden" name="company" value={data.company} />
          <input type="hidden" name="country" value={country} />
          <input type="hidden" name="fp" value={fp} />
          <button disabled={!data.can_search} className="rounded-md border border-border px-3 py-1 text-sm hover:bg-surface-2 disabled:opacity-50">
            {a ? "Look up again" : "Look up the company"}
          </button>
        </form>
      </div>
      {!a && (
        <p className="mt-1 text-sm text-fg-muted">
          {data.can_search
            ? "Claude searches the web for what they do, size, funding and recent news, with links. Takes about 30 seconds, and every job here shares it."
            : "Add a Claude API key to get a summary with sources (what they do, size, funding, recent news)."}
        </p>
      )}
      {a && !a.found && <p className="mt-2 text-sm text-fg-muted">Nothing reliable found online about this company. Common for small or newly renamed firms.</p>}
      {a && a.found && (
        <div className="mt-2 space-y-2 text-sm">
          {a.facts.length > 0 && <p className="flex flex-wrap gap-1.5">{a.facts.map((x) => <span key={x} className="rounded-full bg-surface-2 px-2 py-0.5 text-xs">{x}</span>)}</p>}
          <p>{a.summary}</p>
          {a.news.length > 0 && <div><h3 className="text-xs font-medium text-fg-muted">Recent news</h3><ul className="list-disc pl-5">{a.news.map((x) => <li key={x}>{x}</li>)}</ul></div>}
          {a.tech && <p><b>Tech:</b> {a.tech}</p>}
          <p className="text-xs text-fg-muted">Sources: {a.sources.map((s, i) => <span key={s.url}>{i > 0 && " · "}<a className="text-accent" href={s.url} target="_blank" rel="noreferrer">{s.title}</a></span>)}{data.at && ` · looked up ${data.at.slice(0, 10)}`}</p>
        </div>
      )}
      {known.length > 0 && (
        <p className="mt-3 text-sm">
          <span className="text-fg-muted">From JobRadar&apos;s own data: </span>{known.join(" · ")}.
          {companyPage && <> <Link href={companyHref(data.company)} className="text-accent">Company page →</Link></>}
        </p>
      )}
    </section>
  );
}
