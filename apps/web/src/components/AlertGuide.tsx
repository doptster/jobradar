"use client";

// Where to set up job-alert emails that JobRadar can read. Steps are short on purpose:
// each site moves its buttons around, but "search, then save the search / set an alert" holds.
const SITES: { name: string; url: string; how: string; note?: string }[] = [
  { name: "LinkedIn", url: "https://www.linkedin.com/jobs/", how: "Search a title and place, then turn on “Set alert”." },
  { name: "JobStreet Malaysia", url: "https://my.jobstreet.com/", how: "Search, then “Save search” and keep email alerts on." },
  { name: "JobStreet Singapore", url: "https://sg.jobstreet.com/", how: "The same as Malaysia." },
  { name: "Indeed Malaysia", url: "https://malaysia.indeed.com/", how: "Search, then “Get new jobs for this search by email”." },
  { name: "Indeed Singapore", url: "https://sg.indeed.com/", how: "The same as Malaysia." },
  { name: "NodeFlair", url: "https://nodeflair.com/jobs", how: "Filter the job list, then subscribe to alerts for it.", note: "Tech-only; often lists pay." },
  { name: "Glints", url: "https://glints.com/my", how: "Create a profile with your titles; Glints emails matching jobs." },
  { name: "Hiredly", url: "https://www.hiredly.com/", how: "Create a profile and turn on job alerts." },
  { name: "MyCareersFuture", url: "https://www.mycareersfuture.gov.sg/", how: "Optional: JobRadar already reads it directly every crawl." },
];

export function AlertGuide({ titles }: { titles: string[] }) {
  return (
    <details className="rounded-md border border-border p-3 text-sm" id="alert-guide">
      <summary className="cursor-pointer font-medium">Where to subscribe to job alerts</summary>
      <p className="mt-2 text-xs text-fg-muted">
        Alerts bring in jobs JobRadar can&apos;t crawl (LinkedIn and JobStreet don&apos;t allow it). Use the address you connected above, and one alert per title
        {titles.length ? <>, for example: {titles.slice(0, 4).map((t, i) => <span key={t}>{i ? ", " : ""}<b>{t}</b></span>)}</> : null}.
        Set each to daily or weekly; JobRadar reads them at the next crawl.
      </p>
      <ul className="mt-2 space-y-1.5">
        {SITES.map((s) => (
          <li key={s.name} className="flex flex-col sm:flex-row sm:gap-2">
            <a href={s.url} target="_blank" rel="noreferrer" className="shrink-0 font-medium text-accent hover:underline sm:w-44">{s.name} ↗</a>
            <span className="text-fg-muted">{s.how}{s.note ? <> <i>{s.note}</i></> : null}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
