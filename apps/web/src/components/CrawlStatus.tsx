"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, useTransition } from "react";
import { crawlNow, latestCrawl, type CrawlRun } from "@/lib/actions";

// the API sends UTC times without a zone ("2026-12-06T14:50:50"): read them as UTC, not local
const t = (iso: string) => new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`).getTime();
const ago = (iso: string) => {
  const m = Math.max(0, Math.round((Date.now() - t(iso)) / 60000));
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 48 * 60 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
};
// the API closes runs that stopped responding; this only covers a page left open meanwhile
const stale = (r: CrawlRun) => !r.finished_at && Date.now() - t(r.progress?.at ?? r.started_at) > 20 * 60_000;
const SOURCE: Record<string, string> = {
  mycareersfuture: "MyCareersFuture", greenhouse: "Greenhouse boards", lever: "Lever boards", ashby: "Ashby boards",
  smartrecruiters: "SmartRecruiters boards", workable: "Workable boards", workday: "Workday boards",
  successfactors: "SuccessFactors sites", email_alerts: "job-alert emails", remote_boards: "remote job boards", web_search: "web search",
};
// "reading MyCareersFuture (2 of 6 sources), 420 jobs so far"
const doing = (p: CrawlRun["progress"]) => {
  if (!p?.step) return "";
  if (p.step === "fetching") {
    const n = p.found ? `, ${p.found} jobs so far` : "";
    return p.source ? `reading ${SOURCE[p.source] ?? p.source} (${(p.done ?? 0) + 1} of ${p.total} sources)${n}` : "";
  }
  if (p.step === "processing") return `sorting ${p.found ?? 0} jobs`;
  if (p.step === "scoring") return "scoring jobs against your resume";
  return "";
};

// "Crawl now" plus what the crawl is doing: refreshes itself while a crawl runs, then
// reloads the list when it finishes, and says what was found and which sources failed.
export function CrawlStatus() {
  const router = useRouter();
  const [run, setRun] = useState<CrawlRun | null | undefined>(undefined);
  const [pending, start] = useTransition();
  const [note, setNote] = useState("");
  // after pressing Crawl now, the new run takes a moment to appear: keep checking till it does
  const [waitingSince, setWaitingSince] = useState<number | null>(null);
  const running = !!run && !run.finished_at && !stale(run);

  const poll = useCallback(async () => {
    const r = await latestCrawl().catch(() => null);
    setWaitingSince((w) => (w && r && t(r.started_at) >= w - 5000 ? null : w && Date.now() - w > 90_000 ? null : w));
    setRun((prev) => {
      if (prev && !prev.finished_at && r?.finished_at) router.refresh(); // just finished
      return r;
    });
  }, [router]);

  useEffect(() => { poll(); }, [poll]);
  useEffect(() => {
    if (!running && !waitingSince) return;
    const timer = setInterval(poll, waitingSince ? 2000 : 5000);
    return () => clearInterval(timer);
  }, [running, waitingSince, poll]);

  const errors = run ? Object.entries(run.errors ?? {}) : [];
  return (
    <div className="mt-3 rounded-lg border border-border bg-surface p-3 text-sm" id="crawl-status" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0">
          {run === undefined ? <span className="text-fg-muted">Checking the last crawl…</span>
            : waitingSince && !running ? (
              <><span className="mr-2 inline-block h-2 w-2 animate-pulse rounded-full bg-accent align-middle" aria-hidden /><b>Starting the crawl…</b></>
            ) : running ? (
              <><span className="mr-2 inline-block h-2 w-2 animate-pulse rounded-full bg-accent align-middle" aria-hidden />
                <b>Crawling…</b> started {ago(run.started_at)}{doing(run.progress) ? <>: {doing(run.progress)}</> : null}. Jobs appear when it finishes; the first crawl takes about 5–15 minutes. This page updates by itself.</>
            ) : run && run.finished_at ? (
              <>Last crawl {ago(run.finished_at)}: <b>{run.discovered} new</b>, {run.updated} updated{errors.length ? <>, <span className="text-ok">{errors.length} {errors.length === 1 ? "problem" : "problems"}</span></> : null}.</>
            ) : run && stale(run) ? (
              <span className="text-ok">The last crawl stopped responding. Press Crawl now to run it again.</span>
            ) : (
              <span>No crawl yet. Press <b>Crawl now</b> to find jobs for you.</span>
            )}
          {note && <span className="ml-2 text-fg-muted">{note}</span>}
        </p>
        <button type="button" disabled={pending || running || !!waitingSince} className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2 disabled:opacity-50"
          onClick={() => start(async () => {
            setNote("");
            const clicked = Date.now();
            const r = await crawlNow().catch(() => ({ status: "failed" }));
            if (r.status === "failed") { setNote("Couldn't start the crawl; is the API running?"); return; }
            if (r.status !== "already running") setWaitingSince(clicked);
            await poll();
          })}>{pending ? "Starting…" : running ? "Crawling…" : "Crawl now"}</button>
      </div>
      {errors.length > 0 && !running && (
        <details className="mt-2">
          <summary className="cursor-pointer text-fg-muted">What went wrong</summary>
          <ul className="mt-1 space-y-1 text-xs text-fg-muted">
            {errors.slice(0, 12).map(([k, v]) => <li key={k}><b>{k}</b>: {v}</li>)}
            {errors.length > 12 && <li>…and {errors.length - 12} more</li>}
          </ul>
          <p className="mt-1 text-xs text-fg-muted">Other sources still ran; their jobs are in the list.</p>
        </details>
      )}
    </div>
  );
}
