import { salaryOf, type Job } from "@/lib/api";

export function SalaryText({ job }: { job: Pick<Job, "salary" | "salary_estimate"> }) {
  const s = salaryOf(job);
  if (!s) return <span className="text-fg-muted">Salary not listed</span>;
  return s.estimated ? (
    <span className="text-estimated" title={`Estimated (${s.confidence} confidence)`}>est. {s.text}</span>
  ) : (
    <span>{s.text}</span>
  );
}
