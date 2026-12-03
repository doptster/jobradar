import Link from "next/link";
import { api, type Reminder } from "@/lib/api";

const items = [
  { href: "/", label: "Jobs" },
  { href: "/tracker", label: "Tracker" },
  { href: "/analytics", label: "Analytics" },
  { href: "/resume", label: "Resume" },
  { href: "/prep", label: "Interview prep" },
  { href: "/offers", label: "Offers" },
  { href: "/tuning", label: "Tuning" },
  { href: "/settings", label: "Settings" },
  { href: "/welcome", label: "Setup wizard" },
];

export async function Nav() {
  // The count of tracker to-dos (follow-ups, interviews) shows as a badge.
  const todo = await api<Reminder[]>("/tracker/reminders").then((r) => r.length).catch(() => 0);
  return (
    <nav className="flex gap-1 overflow-x-auto md:flex-col md:gap-0.5">
      {items.map((i) => (
        <Link
          key={i.href}
          href={i.href}
          className="whitespace-nowrap rounded-md px-3 py-2 text-sm text-fg-muted hover:bg-surface-2 hover:text-fg"
        >
          {i.label}
          {i.href === "/tracker" && todo > 0 && (
            <span className="ml-1.5 rounded-full bg-amber-500 px-1.5 text-xs font-medium text-white" aria-label={`${todo} to do`}>{todo}</span>
          )}
        </Link>
      ))}
    </nav>
  );
}
