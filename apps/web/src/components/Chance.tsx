import { chancePct, type Fit } from "@/lib/api";

export function Chance({ fit, long = false }: { fit: Fit | null | undefined; long?: boolean }) {
  const p = chancePct(fit);
  if (p == null) return null;
  return (
    <span className="whitespace-nowrap" title="Estimated chance the employer responds (screening or interview). A rough prior from fit, posting age and channel until you have ~20 outcomes in the tracker, then learned from your own results.">
      {long ? "Interview chance" : "chance"} ~<b className="text-fg">{p}%</b>
    </span>
  );
}
