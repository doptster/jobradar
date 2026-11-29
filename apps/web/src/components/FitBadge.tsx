export function FitBadge({ score }: { score: number | null | undefined }) {
  if (score == null) return <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-border text-xs text-fg-muted">–</span>;
  const tone = score >= 75 ? "bg-good text-white" : score >= 50 ? "bg-ok text-white" : "bg-surface-2 text-fg-muted";
  return (
    <span title={`Fit score ${score}`} className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-sm font-semibold tabular-nums ${tone}`}>
      {Math.round(score)}
    </span>
  );
}
