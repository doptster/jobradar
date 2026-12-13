"use client";

import { useEffect, useState, useTransition } from "react";
import { startCoding, submitCoding } from "@/lib/actions";
import type { CodingRound as Round } from "@/lib/api";
import { describeTest, runTests, type RunOutcome } from "@/lib/codeRunner";
import { FollowUps } from "./MockInterview";

const tone = (n: number) => (n >= 4 ? "bg-good" : n === 3 ? "bg-ok" : "bg-red-500");
const key = (r: Round, i: number, what: string) => `jobradar:coding:${r.id}:${i}:${what}`;

/** Solve the round's problems in JavaScript: tests run in this browser, a timer runs per
 * problem (it starts the first time you open it, and survives a reload), and Submit saves the
 * code for Claude Desktop to review ("Coding round" shortcut). */
export function CodingRound({ appId, initial }: { appId: string; initial: Round | null }) {
  const [r, setR] = useState(initial);
  const [i, setI] = useState(0);
  const [code, setCode] = useState("");
  const [run, setRun] = useState<RunOutcome | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [busy, start] = useTransition();

  const p = r?.problems[i];
  useEffect(() => {
    if (!r || !p) return;
    setCode(localStorage.getItem(key(r, i, "code")) ?? r.attempts[String(i)]?.code ?? p.starter);
    if (!localStorage.getItem(key(r, i, "start"))) localStorage.setItem(key(r, i, "start"), String(Date.now()));
    setRun(null);
  }, [r, p, i]);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  if (!r || !p) {
    return (
      <div className="rounded-lg border border-border bg-surface p-4">
        <button type="button" disabled={busy} onClick={() => start(async () => { const x = await startCoding(appId); if ("error" in x) setErr(x.error); else setR(x); })}
          className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-60">{busy ? "Picking problems…" : "Start a coding round"}</button>
        {err && <p role="alert" className="mt-2 text-sm text-red-600">{err}</p>}
      </div>
    );
  }

  const started = Number(typeof window === "undefined" ? 0 : localStorage.getItem(key(r, i, "start")) ?? 0);
  const elapsed = started ? Math.max(0, (now - started) / 60000) : 0;
  const attempt = r.attempts[String(i)];
  const grade = r.grades[String(i)];
  const passed = run && "results" in run ? run.results.filter((x) => x.ok).length : null;

  const edit = (v: string) => { setCode(v); localStorage.setItem(key(r, i, "code"), v); };
  const test = () => start(async () => setRun(await runTests(code, p)));
  const submit = () => start(async () => {
    const outcome = await runTests(code, p);
    setRun(outcome);
    const n = "results" in outcome ? outcome.results.filter((x) => x.ok).length : 0;
    const x = await submitCoding(appId, i, code, n, started ? Math.round(elapsed * 10) / 10 : null);
    if ("error" in x) setErr(x.error); else { setR(x); setErr(null); }
  });
  const onKey = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== "Tab" || e.shiftKey) return;
    e.preventDefault();
    const t = e.currentTarget, a = t.selectionStart, b = t.selectionEnd;
    edit(code.slice(0, a) + "  " + code.slice(b));
    requestAnimationFrame(() => { t.selectionStart = t.selectionEnd = a + 2; });
  };

  return (
    <div className="space-y-4">
      <nav aria-label="Problems" className="flex flex-wrap items-center gap-2">
        {r.problems.map((q, k) => {
          const g = r.grades[String(k)];
          return (
            <button key={q.id} type="button" onClick={() => setI(k)} aria-current={k === i}
              className={`rounded-full border px-3 py-1 text-sm ${k === i ? "border-accent font-semibold" : "border-border"} ${g ? `${tone(g.score)} text-white` : ""}`}>
              {k + 1}. {q.title}{g ? ` · ${g.score}/5` : r.attempts[String(k)] ? " · submitted" : ""}
            </button>
          );
        })}
        <span className={`ml-auto text-sm tabular-nums ${elapsed > r.minutes ? "text-red-600" : "text-fg-muted"}`} aria-label="Time on this problem">
          {Math.floor(elapsed)}:{String(Math.floor((elapsed % 1) * 60)).padStart(2, "0")} / {r.minutes}:00
        </span>
      </nav>

      <div className="rounded-lg border border-border bg-surface p-4">
        <h2 className="font-semibold">{p.title}</h2>
        <div className="mt-2 whitespace-pre-wrap text-sm">{p.statement}</div>
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-fg-muted">Hint</summary>
          <ul className="mt-1 list-disc pl-5">{p.hints.map((h) => <li key={h}>{h}</li>)}</ul>
        </details>
        <textarea aria-label="Your code (JavaScript)" spellCheck={false} value={code} onChange={(e) => edit(e.target.value)} onKeyDown={onKey}
          className="mt-3 block h-80 w-full rounded-md border border-border bg-surface-2 p-3 font-mono text-sm" />
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button type="button" onClick={test} disabled={busy} className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2 disabled:opacity-60">Run tests</button>
          <button type="button" onClick={submit} disabled={busy || !code.trim()} className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60">{busy ? "Running…" : "Submit"}</button>
          <button type="button" onClick={() => { if (confirm("Replace your code with the starter?")) edit(p.starter); }} className="text-sm text-fg-muted hover:underline">Reset</button>
          {passed != null && <span className="text-sm">{passed} of {p.tests.length} tests pass</span>}
        </div>
        {run && "error" in run && <p role="alert" className="mt-2 font-mono text-sm text-red-600">{run.error}</p>}
        {run && "results" in run && (
          <ul className="mt-2 space-y-1 font-mono text-xs">
            {run.results.map((x, k) => (
              <li key={k} className={x.ok ? "text-good" : "text-red-600"}>
                {x.ok ? "✓" : "✗"} {describeTest(p, k)}
                {!x.ok && <span className="block pl-4 text-fg-muted">expected {JSON.stringify(p.tests[k].expected)}, got {x.error ?? x.got}</span>}
              </li>
            ))}
          </ul>
        )}
        {err && <p role="alert" className="mt-2 text-sm text-red-600">{err}</p>}
      </div>

      {attempt && (
        <div className="rounded-lg border border-border bg-surface p-4 text-sm">
          <p>Submitted: {attempt.passed} of {attempt.total} tests{attempt.minutes != null ? ` in ${attempt.minutes} min` : ""}.{" "}
            {grade ? "" : <>Now open Claude Desktop, choose the <b>Coding round</b> shortcut for this job and say you&apos;ve submitted: Claude asks follow-ups and grades it.</>}</p>
          {grade && (
            <div className="mt-3 space-y-2">
              <p><span className={`mr-2 rounded px-2 py-0.5 font-semibold text-white ${tone(grade.score)}`}>{grade.score} / 5</span><span className="text-xs text-fg-muted">graded in Claude</span></p>
              <FollowUps items={grade.follow_ups} />
              <div className="grid gap-3 sm:grid-cols-2">
                <div><h3 className="font-medium">What worked</h3><ul className="list-disc pl-5">{grade.worked.map((w) => <li key={w}>{w}</li>)}</ul></div>
                <div><h3 className="font-medium">What&apos;s missing</h3><ul className="list-disc pl-5">{grade.missing.map((w) => <li key={w}>{w}</li>)}</ul></div>
              </div>
            </div>
          )}
        </div>
      )}
      <button type="button" disabled={busy} onClick={() => { if (confirm("Start a new round with different problems?")) start(async () => { const x = await startCoding(appId); if ("error" in x) setErr(x.error); else { setR(x); setI(0); } }); }}
        className="text-sm text-accent disabled:opacity-60">New round with different problems</button>
    </div>
  );
}
