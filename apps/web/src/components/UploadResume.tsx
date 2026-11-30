"use client";

import { useActionState, useEffect, useRef } from "react";
import { uploadResume } from "@/lib/actions";

export function UploadResume({ hasResume, onUploaded }: { hasResume: boolean; onUploaded?: () => void }) {
  type S = { error?: string; done?: number };
  const [state, action, pending] = useActionState(
    async (_: S, fd: FormData): Promise<S> => {
      const r = await uploadResume(fd);
      return r.error ? r : { done: Date.now() };
    }, {} as S,
  );
  const seen = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (state.done && state.done !== seen.current) { seen.current = state.done; onUploaded?.(); }
  }, [state.done, onUploaded]);
  return (
    <form action={action} className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface p-4">
      <input type="file" name="file" accept="application/pdf" required className="text-sm" />
      <button disabled={pending} className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-60">
        {pending ? "Reading…" : hasResume ? "Replace resume" : "Upload resume"}
      </button>
      {state.error && <p className="w-full text-sm text-red-500">{state.error}</p>}
      {state.done && !state.error && <p className="w-full text-sm text-good">Resume uploaded.</p>}
    </form>
  );
}
