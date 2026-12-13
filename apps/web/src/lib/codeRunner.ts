import type { CodingProblem } from "./api";

export type TestResult = { ok: boolean; got?: string; error?: string };
export type RunOutcome = { results: TestResult[] } | { error: string };

/** Runs in a Web Worker, so the user's code can't touch the page and an endless loop can be
 * stopped. Results are compared as JSON with sorted keys; a method that returns nothing
 * counts as null. */
const WORKER = `
const canon = (x) => JSON.stringify(x, (k, v) =>
  v && typeof v === "object" && !Array.isArray(v)
    ? Object.fromEntries(Object.keys(v).sort().map((key) => [key, v[key]]))
    : v === undefined ? null : v);
const clone = (x) => JSON.parse(JSON.stringify(x));
self.onmessage = (e) => {
  const { code, kind, name, tests } = e.data;
  let target;
  try {
    target = new Function(code + "\\n;return typeof " + name + " !== 'undefined' ? " + name + " : undefined;")();
  } catch (err) {
    self.postMessage({ error: String(err) });
    return;
  }
  if (typeof target !== "function") {
    self.postMessage({ error: "Define " + (kind === "class" ? "class " : "function ") + name + "." });
    return;
  }
  const results = tests.map((t) => {
    try {
      let got;
      if (kind === "class") {
        const o = new target(...clone(t.ctor));
        got = t.ops.map(([m, ...a]) => {
          const r = o[m](...clone(a));
          return r === undefined ? null : r;
        });
      } else {
        got = target(...clone(t.args));
      }
      const g = canon(got === undefined ? null : got);
      return { ok: g === canon(t.expected), got: g };
    } catch (err) {
      return { ok: false, error: String(err) };
    }
  });
  self.postMessage({ results });
};`;

export function runTests(code: string, p: CodingProblem, timeoutMs = 3000): Promise<RunOutcome> {
  const url = URL.createObjectURL(new Blob([WORKER], { type: "text/javascript" }));
  const w = new Worker(url);
  return new Promise((resolve) => {
    const done = (o: RunOutcome) => {
      clearTimeout(timer);
      w.terminate();
      URL.revokeObjectURL(url);
      resolve(o);
    };
    const timer = setTimeout(() => done({ error: `Stopped after ${timeoutMs / 1000} s: is there an endless loop?` }), timeoutMs);
    w.onmessage = (e: MessageEvent<RunOutcome>) => done(e.data);
    w.onerror = (e) => done({ error: e.message || "The code failed to run." });
    w.postMessage({ code, kind: p.kind, name: p.name, tests: p.tests });
  });
}

/** A short description of a test's input, for the results list. */
export function describeTest(p: CodingProblem, i: number): string {
  const t = p.tests[i];
  const s = p.kind === "class" ? `new ${p.name}(${(t.ctor ?? []).map((x) => JSON.stringify(x)).join(", ")}), then ${(t.ops ?? []).map(([m, ...a]) => `${m}(${a.map((x) => JSON.stringify(x)).join(", ")})`).join(", ")}` : `${p.name}(${(t.args ?? []).map((x) => JSON.stringify(x)).join(", ")})`;
  return s.length > 200 ? `${s.slice(0, 197)}…` : s;
}
