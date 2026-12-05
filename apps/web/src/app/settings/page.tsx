import { BoardSuggestions } from "@/components/BoardSuggestions";
import { CaptureButton } from "@/components/CaptureButton";
import { DigestCard } from "@/components/DigestCard";
import { PrefsEditor } from "@/components/PrefsEditor";
import { SalaryDataCard } from "@/components/SalaryDataCard";
import { api, maybe, type KnownBoards, type PrefsOut, type StarterList, type Resume, type BoardSuggestion, type DigestPreview, type SalaryData, type SalaryPoint } from "@/lib/api";

type Modules = Record<string, { active: string | null; available: string[] }>;

export default async function SettingsPage() {
  const [prefs, known, starter, modules, salData, points, boards, digest] = await Promise.all([
    api<PrefsOut>("/preferences"), api<KnownBoards>("/boards/known"), api<StarterList>("/boards/starter").catch(() => undefined), api<Modules>("/modules").catch(() => ({} as Modules)),
    api<SalaryData>("/salary/data").catch(() => null), api<SalaryPoint[]>("/salary/points").catch(() => [] as SalaryPoint[]),
    api<BoardSuggestion[]>("/boards/suggestions").catch(() => [] as BoardSuggestion[]),
    api<DigestPreview>("/notify/digest").catch(() => null),
  ]);
  return (
    <section className="max-w-3xl space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Settings</h1>
        <p className="mt-1 text-sm text-fg-muted">Your search preferences. Saving recalculates every job&apos;s fit score; new sources take effect at the next crawl.</p>
      </div>
      <BoardSuggestions items={boards} />
      <PrefsEditor hasResume={!!(await maybe<Resume>("/resume").catch(() => null))} initial={prefs.preferences} known={known} starter={starter} mode="settings" />
      <CaptureButton />
      <DigestCard initial={prefs.preferences.notify} preview={digest} />
      {salData && <SalaryDataCard data={salData} points={points} />}
      <details className="rounded-lg border border-border bg-surface p-4 text-sm">
        <summary className="cursor-pointer font-medium">Installed modules (set in config.yaml)</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-left">
            <thead className="text-fg-muted"><tr><th className="py-1">Module</th><th>Active</th><th>Installed</th></tr></thead>
            <tbody className="divide-y divide-border">
              {Object.entries(modules).map(([k, v]) => (
                <tr key={k}><td className="py-1 font-mono">{k}</td><td>{v.active ?? "–"}</td><td>{v.available.join(", ") || "–"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-fg-muted">Storage, LLM provider and API keys stay in config.yaml and .env on the server.</p>
      </details>
    </section>
  );
}
