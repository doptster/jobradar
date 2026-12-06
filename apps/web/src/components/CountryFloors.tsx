"use client";

// A separate minimum pay per country (e.g. MYR for Malaysia, SGD for Singapore), since the
// cost of living differs. A blank row falls back to the overall minimum.
export type CountryFloor = { min_monthly: number | null; currency: string | null };
export type ByCountry = Record<string, CountryFloor>;

const NAMES: Record<string, string> = { MY: "Malaysia", SG: "Singapore" };
const LOCAL: Record<string, string> = { MY: "MYR", SG: "SGD" };
const CURRENCIES = ["MYR", "SGD", "USD"];

export function CountryFloors({ countries, value, onChange, input }: { countries: string[]; value: ByCountry; onChange: (v: ByCountry) => void; input: string }) {
  const shown = countries.filter((c) => NAMES[c]);
  if (!shown.length) return null;
  const set = (c: string, patch: Partial<CountryFloor>) => {
    const base: CountryFloor = value[c] ?? { min_monthly: null, currency: LOCAL[c] };
    onChange({ ...value, [c]: { ...base, ...patch } });
  };
  return (
    <fieldset className="space-y-2" id="country-floors">
      <legend className="text-sm font-medium">Minimum per country <span className="font-normal text-fg-muted">(optional: cost of living differs)</span></legend>
      {shown.map((c) => {
        const v = value[c];
        return (
          <div key={c} className="flex flex-wrap items-center gap-2 text-sm" data-country={c}>
            <span className="w-24">{NAMES[c]}</span>
            <span className="flex">
              <input type="number" min={0} step={500} className={`${input} w-36 rounded-r-none`} placeholder="same as above"
                value={v?.min_monthly ?? ""} aria-label={`Minimum monthly pay in ${NAMES[c]}`}
                onChange={(e) => set(c, { min_monthly: e.target.value === "" ? null : +e.target.value })} />
              <select className={`${input} rounded-l-none border-l-0`} value={v?.currency ?? LOCAL[c]} aria-label={`Currency for ${NAMES[c]}`}
                onChange={(e) => set(c, { currency: e.target.value })}>
                {CURRENCIES.map((x) => <option key={x}>{x}</option>)}
              </select>
            </span>
          </div>
        );
      })}
      <p className="text-xs text-fg-muted">Each job is checked against the minimum for its country. Leave a row blank to use the minimum above.</p>
    </fieldset>
  );
}
