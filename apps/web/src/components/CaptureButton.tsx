"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

/** The bookmarklet, built for this JobRadar's own address. It reads the page you're on (your
 *  selection if you selected the job text, otherwise the visible text), opens JobRadar, and
 *  sends it only to this address once JobRadar says it's ready. */
export function bookmarklet(origin: string): string {
  const code = `(()=>{const J=${JSON.stringify(origin)};const s=String(getSelection()||"");const d={type:"jobradar-capture",url:location.href,title:document.title,text:(s.length>200?s:document.body.innerText).slice(0,40000)};const w=window.open(J+"/jobs/capture","jobradar");const on=e=>{if(e.origin===J&&e.data&&e.data.type==="jobradar-ready"){w.postMessage(d,J);removeEventListener("message",on)}};addEventListener("message",on)})()`;
  return `javascript:${encodeURIComponent(code)}`;
}

export function CaptureButton() {
  const ref = useRef<HTMLAnchorElement>(null);
  const [origin, setOrigin] = useState("");
  useEffect(() => {
    setOrigin(window.location.origin);
    // React refuses javascript: links in JSX, so the bookmark's link is set here.
    ref.current?.setAttribute("href", bookmarklet(window.location.origin));
  }, []);
  return (
    <div id="capture" className="rounded-lg border border-border bg-surface p-4 text-sm">
      <h2 className="font-medium">Add to JobRadar button</h2>
      <p className="mt-1 text-fg-muted">
        Saw a job on LinkedIn, JobStreet or a careers page? This button sends the page you&apos;re looking at to JobRadar, where it&apos;s scored
        like any other job. It reads only what your browser shows you; JobRadar never visits those sites itself.
      </p>
      <ol className="mt-2 list-decimal space-y-1 pl-5">
        <li>Show your browser&apos;s bookmarks bar (Ctrl+Shift+B, or ⌘+Shift+B on a Mac).</li>
        <li>
          Drag this to the bookmarks bar:{" "}
          <a ref={ref} onClick={(e) => e.preventDefault()} draggable className="ml-1 inline-block cursor-grab rounded-md bg-accent px-3 py-1 font-medium text-white">
            + JobRadar
          </a>
        </li>
        <li>On a job page, click it. If the page is busy, select the job text first; the button sends your selection instead.</li>
      </ol>
      <p className="mt-2 text-xs text-fg-muted">
        It sends the page only to {origin || "this JobRadar"}. On a phone, use <Link className="underline" href="/jobs/new">Add a job</Link> and paste instead.
      </p>
    </div>
  );
}
