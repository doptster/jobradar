import { TuningEditor } from "@/components/TuningEditor";
import { DiscoverCard } from "@/components/DiscoverCard";
import { FeedbackCard } from "@/components/FeedbackCard";
import { api, type FeedbackSummary, type PrefsOut, type SimilarCompany, type TitleSuggestion, type TuningOut } from "@/lib/api";

export default async function TuningPage() {
  const [t, prefs, titles, companies] = await Promise.all([
    api<TuningOut>("/tuning"),
    api<PrefsOut>("/preferences"),
    api<TitleSuggestion[]>("/discover/titles").catch(() => []),
    api<SimilarCompany[]>("/discover/companies").catch(() => []),
  ]);
  const fb = await api<FeedbackSummary>("/feedback").catch(() => null);
  return (
    <section className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Tuning</h1>
        <p className="mt-1 max-w-3xl text-sm text-fg-muted">
          Tell JobRadar which kinds of jobs you want. The preview shows how your list re-ranks before you save.
          Hidden jobs aren&apos;t deleted: change your mind here and they come back.
        </p>
      </div>
      <TuningEditor initial={t} search={prefs.preferences.search} />
      {fb && <FeedbackCard f={fb} />}
      <DiscoverCard titles={titles} companies={companies} />
    </section>
  );
}
