import Link from "next/link";

const items = [
  { href: "/", label: "Jobs" },
  { href: "/tracker", label: "Tracker" },
  { href: "/analytics", label: "Analytics" },
  { href: "/resume", label: "Resume" },
  { href: "/prep", label: "Interview prep" },
  { href: "/tuning", label: "Tuning" },
  { href: "/settings", label: "Settings" },
  { href: "/welcome", label: "Setup wizard" },
];

export function Nav() {
  return (
    <nav className="flex gap-1 overflow-x-auto md:flex-col md:gap-0.5">
      {items.map((i) => (
        <Link
          key={i.href}
          href={i.href}
          className="whitespace-nowrap rounded-md px-3 py-2 text-sm text-fg-muted hover:bg-surface-2 hover:text-fg"
        >
          {i.label}
        </Link>
      ))}
    </nav>
  );
}
