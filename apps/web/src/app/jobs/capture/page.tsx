"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ManualJobForm, type ManualInitial } from "@/components/ManualJobForm";
import { captureManual } from "@/lib/actions";

// Opened by the "Add to JobRadar" bookmark button. This window tells the job page it's ready;
// the button then sends what you were viewing (page title, link, text). Nothing is saved
// until you press "Add and score it".
type Msg = { type: "jobradar-capture"; url: string; title: string; text: string };

function isCapture(d: unknown): d is Msg {
  const m = d as Partial<Msg> | null;
  return !!m && m.type === "jobradar-capture" && typeof m.text === "string" && typeof m.url === "string" && typeof m.title === "string";
}

export default function CapturePage() {
  const [state, setState] = useState<"waiting" | "reading" | "none" | "error">("waiting");
  const [initial, setInitial] = useState<ManualInitial | null>(null);
  const [site, setSite] = useState("");

  useEffect(() => {
    if (!window.opener) { setState("none"); return; }
    const onMessage = async (e: MessageEvent) => {
      if (!isCapture(e.data)) return;
      window.removeEventListener("message", onMessage);
      setState("reading");
      setSite(new URL(e.origin).hostname.replace(/^www\./, ""));
      const r = await captureManual({ page_title: e.data.title.slice(0, 500), url: e.data.url.slice(0, 2000), text: e.data.text.slice(0, 40000) });
      if ("error" in r) { setState("error"); return; }
      setInitial({ url: r.url, title: r.title, company: r.company, location: r.location, country: r.country ?? "", description: r.description });
    };
    window.addEventListener("message", onMessage);
    window.opener.postMessage({ type: "jobradar-ready" }, "*"); // carries no data
    const t = setTimeout(() => setState((s) => (s === "waiting" ? "none" : s)), 8000);
    return () => { window.removeEventListener("message", onMessage); clearTimeout(t); };
  }, []);

  return (
    <section className="max-w-3xl space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Add a job</h1>
        {initial ? (
          <p className="mt-1 text-sm text-fg-muted">From {site || "the page you were viewing"}. Check the fields, then add it: it&apos;s scored like any other job.</p>
        ) : state === "none" ? (
          <p className="mt-1 text-sm text-fg-muted">This page is opened by the <Link className="text-accent underline" href="/settings#capture">Add to JobRadar button</Link> from a job page. You can also <Link className="text-accent underline" href="/jobs/new">paste a job</Link>.</p>
        ) : state === "error" ? (
          <p className="mt-1 text-sm text-red-600">Couldn&apos;t read that page. Try selecting the job text first, then press the button again, or <Link className="underline" href="/jobs/new">paste it</Link>.</p>
        ) : (
          <p className="mt-1 text-sm text-fg-muted">Reading the job page…</p>
        )}
      </div>
      {initial && <ManualJobForm initial={initial} note="Filled in from the page. Check it before saving." />}
    </section>
  );
}
