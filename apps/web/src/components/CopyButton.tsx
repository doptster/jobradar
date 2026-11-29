"use client";

import { useState } from "react";

export function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" onClick={async () => { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); }}
      className="rounded border border-border px-2 py-0.5 text-xs hover:bg-surface-2">
      {done ? "Copied" : "Copy"}
    </button>
  );
}
