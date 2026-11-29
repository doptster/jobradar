import { salaryOf, type Job } from "@/lib/api";

export function SalaryText({ job, detail = false }: { job: Pick<Job, "salary" | "salary_estimate">; detail?: boolean }) {
  const s = salaryOf(job);
  if (!s) return <span className="text-fg-muted">Salary not listed</span>;
  if (!s.estimated) return <span>{s.text}</span>;
  return (
    <span className="text-estimated" title={`Estimated from similar jobs that list salaries (${s.confidence} confidence)`}>
      est. {s.text} <span className="text-xs opacity-80">· {s.confidence} confidence</span>
      {detail && <span className="mt-1 block text-xs text-fg-muted">Estimated from similar roles that list pay (P25–P75). Use as a reference, not a quote.</span>}
    </span>
  );
}
