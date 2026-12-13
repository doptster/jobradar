"use client";

import { useState, useTransition } from "react";
import { answerMock, startMock } from "@/lib/actions";
import type { MockGrade, MockSession } from "@/lib/api";
import { input } from "./PrefsEditor";

const CAT: Record<string, string> = { system_design: "System design", behavioural: "Behavioural", leadership: "Leadership", dsa: "Coding" };
const tone = (n: number) => (n >= 4 ? "bg-good" : n === 3 ? "bg-ok" : "bg-red-500");

/** `readOnly`: no LLM key here, so answers are given and graded in Claude Desktop (the
 * "Mock interview" shortcut); this shows the results. */
export function MockInterview({ appId, initial, readOnly = false }: { appId: string; initial: MockSession | null; readOnly?: boolean }) {
  const [s, setS] = useState(initial);
  const [i, setI] = useState(() => (initial ? Math.min(Object.keys(initial.grades).length, initial.questions.length - 1) : 0));
  const [draft, setDraft] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, start] = useTransition();

  const begin = () => start(async () => {
    const r = await startMock(appId);
    if ("error" in r) setErr(r.error); else { setS(r); setI(0); setDraft(""); setErr(null); }
  });
  const submit = () => start(async () => {
    if (!s) return;
    const r = await answerMock(appId, i, draft);
    if ("error" in r) { setErr(r.error); return; }
    setErr(null);
    setS({ ...s, grades: { ...s.grades, [String(i)]: r } });
  });

  if (!s) {
    return (
      <div className="rounded-lg border border-border bg-surface p-4">
        <button type="button" onClick={begin} disabled={busy} className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-60">{busy ? "Picking questions…" : "Start a mock interview"}</button>
        {err && <p role="alert" className="mt-2 text-sm text-red-600">{err}</p>}
      </div>
    );
  }
  const q = s.questions[i];
  const g: MockGrade | undefined = s.grades[String(i)];
  const graded = Object.values(s.grades);
  const avg = graded.length ? graded.reduce((x, y) => x + y.score, 0) / graded.length : null;

  return (
    <div className="space-y-4">
      <nav aria-label="Questions" className="flex flex-wrap items-center gap-2">
        {s.questions.map((_, k) => {
          const gk = s.grades[String(k)];
          return (
            <button key={k} type="button" onClick={() => { setI(k); setDraft(""); setErr(null); }} aria-current={k === i}
              className={`h-8 w-8 rounded-full border text-sm ${k === i ? "border-accent font-semibold" : "border-border"} ${gk ? `${tone(gk.score)} text-white` : ""}`}>
              {gk ? gk.score : k + 1}
            </button>
          );
        })}
        <span className="ml-auto text-sm text-fg-muted">{avg != null ? `Average ${avg.toFixed(1)} / 5 · ${graded.length} of ${s.questions.length} answered` : "Not answered yet"}</span>
      </nav>

      <div className="rounded-lg border border-border bg-surface p-4">
        <p className="text-xs text-fg-muted">
          {CAT[q.category] ?? q.category} · proves: {q.proves}{q.gap && <span className="ml-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-amber-700 dark:text-amber-300">not in your resume yet</span>}
        </p>
        <p className="mt-1 font-medium">{q.question}</p>
        {q.jd_line && <p className="mt-1 text-xs text-fg-muted">The job says: “{q.jd_line}”</p>}
        {q.resume_line && !q.question.includes(q.resume_line) && <p className="mt-1 text-xs text-fg-muted">Your resume says: “{q.resume_line}”</p>}

        {!g && readOnly ? (
          <p className="mt-3 text-sm text-fg-muted">Not answered yet.</p>
        ) : !g ? (
          <>
            <textarea aria-label="Your answer" className={`${input} mt-3 block h-44 w-full text-sm`} value={draft} onChange={(e) => setDraft(e.target.value)}
              placeholder="Situation, what you did, the result (with a number if you have one)…" />
            <button type="button" onClick={submit} disabled={busy || !draft.trim()} className="mt-2 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60">{busy ? "Grading…" : "Grade my answer"}</button>
          </>
        ) : (
          <div className="mt-3 space-y-3 text-sm">
            <p className="whitespace-pre-wrap rounded-md bg-surface-2 p-3 text-fg-muted">{g.answer}</p>
            <FollowUps items={g.follow_ups} />
            <p><span className={`mr-2 rounded px-2 py-0.5 font-semibold text-white ${tone(g.score)}`}>{g.score} / 5</span>{g.score >= 4 ? "Strong for this level." : g.score === 3 ? "Acceptable; it can be sharper." : "Needs work before the real thing."}{g.by === "claude" && <span className="ml-2 text-xs text-fg-muted">· graded in Claude</span>}</p>
            <div className="grid gap-3 sm:grid-cols-2">
              <div><h3 className="font-medium">What worked</h3><ul className="mt-1 list-disc pl-5">{g.worked.map((w) => <li key={w}>{w}</li>)}</ul></div>
              <div><h3 className="font-medium">What&apos;s missing</h3><ul className="mt-1 list-disc pl-5">{g.missing.map((w) => <li key={w}>{w}</li>)}</ul></div>
            </div>
            {g.stronger && (
              <div>
                <h3 className="font-medium">A stronger answer, from your resume and what you wrote</h3>
                <p className="mt-1 whitespace-pre-wrap rounded-md border border-border p-3">{g.stronger}</p>
              </div>
            )}
            {g.note && <p className="text-xs text-fg-muted">{g.note}</p>}
            <div className="flex flex-wrap gap-2">
              {i < s.questions.length - 1 && <button type="button" onClick={() => { setI(i + 1); setDraft(""); }} className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2">Next question</button>}
              {!readOnly && <button type="button" onClick={() => { const copy = { ...s.grades }; delete copy[String(i)]; setS({ ...s, grades: copy }); setDraft(g.answer); }} className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2">Try again</button>}
            </div>
          </div>
        )}
        {err && <p role="alert" className="mt-2 text-sm text-red-600">{err}</p>}
      </div>
      {!readOnly && <button type="button" onClick={begin} disabled={busy} className="text-sm text-accent disabled:opacity-60">Start over with new questions</button>}
    </div>
  );
}

/** The interviewer's follow-ups and your answers. */
export function FollowUps({ items }: { items?: { question: string; answer: string }[] }) {
  if (!items?.length) return null;
  return (
    <div className="space-y-2 border-l-2 border-border pl-3">
      {items.map((f, k) => (
        <div key={k}>
          <p className="font-medium">Follow-up: {f.question}</p>
          <p className="whitespace-pre-wrap text-fg-muted">{f.answer}</p>
        </div>
      ))}
    </div>
  );
}
