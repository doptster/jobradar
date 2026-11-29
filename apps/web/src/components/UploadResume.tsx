"use client";

import { useActionState } from "react";
import { uploadResume } from "@/lib/actions";

export function UploadResume({ hasResume }: { hasResume: boolean }) {
  const [state, action, pending] = useActionState(
    async (_: { error?: string }, fd: FormData) => uploadResume(fd), {},
  );
  return (
    <form action={action} className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface p-4">
      <input type="file" name="file" accept="application/pdf" required className="text-sm" />
      <button disabled={pending} className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-60">
        {pending ? "Reading…" : hasResume ? "Replace resume" : "Upload resume"}
      </button>
      {state.error && <p className="w-full text-sm text-red-500">{state.error}</p>}
    </form>
  );
}
