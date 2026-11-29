import { api } from "@/lib/api";

type Modules = Record<string, { active: string | null; available: string[] }>;

export default async function SettingsPage() {
  let modules: Modules = {};
  try {
    modules = await api<Modules>("/modules");
  } catch {}
  return (
    <section>
      <h1 className="text-2xl font-semibold">Settings</h1>
      <p className="mt-2 text-sm text-fg-muted">
        Preferences live in <code>config/config.yaml</code>. Active module implementations:
      </p>
      <table className="mt-4 w-full text-left text-sm">
        <thead className="text-fg-muted"><tr><th className="py-2">Module</th><th>Active</th><th>Installed</th></tr></thead>
        <tbody className="divide-y divide-border">
          {Object.entries(modules).map(([k, v]) => (
            <tr key={k}><td className="py-2 font-mono">{k}</td><td>{v.active ?? "—"}</td><td>{v.available.join(", ") || "—"}</td></tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
