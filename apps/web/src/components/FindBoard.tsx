"use client";

import { useState, useTransition } from "react";
import { findCompanyBoard, watchBoard } from "@/lib/actions";

/** Look for the company's own job board, then offer to watch it (one request per ATS). */
export function FindBoard({ companyKey, fp }: { companyKey: string; fp: string }) {
  const [state, setState] = useState<"idle" | "none" | { ats: string; board: string; jobs: number }>("idle");
  const [pending, start] = useTransition();
  if (state === "idle")
    return (
      <button disabled={pending} onClick={() => start(async () => setState((await findCompanyBoard(companyKey)) ?? "none"))}
        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2 disabled:opacity-60">
        {pending ? "Looking…" : "Find its job board"}
      </button>
    );
  if (state === "none") return <p className="text-sm text-fg-muted">No public board found on Greenhouse, Lever, Ashby or SmartRecruiters under this name.</p>;
  return (
    <form action={watchBoard} className="flex flex-wrap items-center gap-2 text-sm">
      <input type="hidden" name="ats" value={state.ats} /><input type="hidden" name="board" value={state.board} /><input type="hidden" name="fp" value={fp} />
      <span>Found on {state.ats} ({state.jobs} open jobs).</span>
      <button className="rounded-md bg-accent px-3 py-1.5 text-white">Watch this board</button>
    </form>
  );
}
