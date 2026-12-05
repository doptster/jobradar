import { PrefsEditor } from "@/components/PrefsEditor";
import { api, maybe, type KnownBoards, type PrefsOut, type StarterList, type Resume } from "@/lib/api";

export default async function WelcomePage() {
  const [prefs, known, starter] = await Promise.all([api<PrefsOut>("/preferences"), api<KnownBoards>("/boards/known"), api<StarterList>("/boards/starter").catch(() => undefined)]);
  return (
    <section className="max-w-3xl space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Set up JobRadar</h1>
        <p className="mt-1 text-sm text-fg-muted">Start with your resume (required): JobRadar reads it to find the titles that fit you and to score every job against it. Every other step can be changed later in Settings.</p>
      </div>
      <PrefsEditor hasResume={!!(await maybe<Resume>("/resume").catch(() => null))} initial={prefs.preferences} known={known} starter={starter} mode="wizard" />
    </section>
  );
}
