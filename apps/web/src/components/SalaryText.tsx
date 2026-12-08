import Link from "next/link";
import { salaryOf, type Job } from "@/lib/api";

const NAME: Record<string, string> = { MY: "Malaysia", SG: "Singapore" };

const WHY: Record<string, string> = {
  high: "Lots of comparable listed salaries in this market and a narrow range.",
  medium: "Based on dozens to a few hundred listed salaries in this market; the range is the middle 50%.",
  low: "Few comparable listed salaries; treat as a rough guide.",
};

export function SalaryText({ job, detail = false }: { job: Pick<Job, "salary" | "salary_estimate" | "country">; detail?: boolean }) {
  const s = salaryOf(job);
  if (!s) {
    return (
      <span className="text-fg-muted" title="The posting doesn't list pay, and there isn't enough listed-salary data for this market to estimate honestly.">
        Salary not listed{detail && <> · no estimate (too little {job.country} salary data yet; <Link href="/settings#salary-data" className="text-accent">add some</Link>)</>}
      </span>
    );
  }
  const conv = s.converted && <span className="text-fg-muted"> ({s.converted})</span>;
  if (!s.estimated) {
    return <span>{s.text}{conv} <span className="ml-1 rounded bg-surface-2 px-1.5 py-0.5 text-[11px] text-fg-muted">listed</span></span>;
  }
  if (s.derived) {
    const from = NAME[s.derived.from] ?? s.derived.from;
    const why = `Too little ${NAME[job.country] ?? job.country} salary data yet, so this is ${from} pay for a similar role × ${s.derived.ratio}. A rough guide only.`;
    return (
      <span className="text-estimated" title={why}>
        est. {s.text}{conv} <span className="text-xs opacity-80">· from {from} pay</span>
        {detail && <span className="mt-1 block text-xs text-fg-muted">{why} It switches to real {job.country} data once there&apos;s enough (<Link href="/settings#salary-data" className="text-accent">salary data</Link>).</span>}
      </span>
    );
  }
  return (
    <span className="text-estimated" title={`Estimated from similar roles that list pay. ${WHY[s.confidence]}`}>
      est. {s.text}{conv} <span className="text-xs opacity-80">· {s.confidence} confidence</span>
      {detail && <span className="mt-1 block text-xs text-fg-muted">Estimated from similar roles that list pay (P25–P75). {WHY[s.confidence]} Use as a reference, not a quote.</span>}
    </span>
  );
}
