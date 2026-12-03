import { OffersEditor } from "@/components/OffersEditor";
import { api, type Application, type OffersOut } from "@/lib/api";

export default async function OffersPage({ searchParams }: { searchParams: Promise<{ app?: string }> }) {
  const { app } = await searchParams;
  const [data, apps] = await Promise.all([
    api<OffersOut>("/offers"),
    api<Application[]>("/applications").catch(() => [] as Application[]),
  ]);
  const from = app ? apps.find((a) => a.id === app) : undefined;
  return (
    <section className="max-w-5xl space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Offers</h1>
        <p className="mt-1 text-sm text-fg-muted">
          Compare offers by what you keep: tax, EPF or CPF, SOCSO/EIS, then the monthly costs you enter (rent, transport, family). Amounts are estimates from the published rates; check them against a payslip or a tax adviser.
        </p>
      </div>
      <OffersEditor initial={data} from={from ? { id: from.id, label: from.job ? `${from.job.company}, ${from.job.title}` : "New offer", country: from.job?.country === "SG" ? "SG" : "MY" } : undefined} />
    </section>
  );
}
