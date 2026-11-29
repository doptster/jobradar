import { STATUS_LABEL, type Status } from "@/lib/api";

export function StatusPill({ status }: { status: Status }) {
  return <span className="rounded-full bg-surface-2 px-2.5 py-0.5 text-xs font-medium text-fg">{STATUS_LABEL[status]}</span>;
}
