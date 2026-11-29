// Lightweight chart marks: plain HTML/SVG, CSS tokens, native hover tooltips (title).
// Specs: thin marks, 4px rounded data-ends, 2px gaps between fills, recessive grid,
// legend for >= 2 series, text in text tokens (never series colors).

export const SERIES = ["var(--series-1)", "var(--series-2)"];

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-4 text-xs text-fg-muted">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: i.color }} />{i.label}
        </li>
      ))}
    </ul>
  );
}

/** Vertical stacked columns (one per week). Series order fixed by `keys`. */
export function StackedColumns({ data, keys, colors, height = 160 }: {
  data: { label: string; values: Record<string, number> }[]; keys: string[]; colors: string[]; height?: number;
}) {
  const max = Math.max(1, ...data.map((d) => keys.reduce((n, k) => n + (d.values[k] ?? 0), 0)));
  const ticks = [0, Math.round(max / 2), max];
  return (
    <div className="flex gap-2">
      <div className="flex flex-col justify-between text-right text-[10px] text-fg-muted tabular-nums" style={{ height }}>
        {[...ticks].reverse().map((t) => <span key={t}>{t}</span>)}
      </div>
      <div className="relative flex-1">
        <div className="absolute inset-x-0 top-0 border-t border-grid" />
        <div className="absolute inset-x-0 top-1/2 border-t border-grid" />
        <div className="relative flex items-end gap-[2px] border-b border-grid" style={{ height }}>
          {data.map((d) => {
            const total = keys.reduce((n, k) => n + (d.values[k] ?? 0), 0);
            return (
              <div key={d.label} className="group flex h-full flex-1 flex-col justify-end gap-[2px]"
                title={`Week of ${d.label}\n${keys.map((k) => `${k}: ${d.values[k] ?? 0}`).join("\n")}\nTotal: ${total}`}>
                {[...keys].reverse().map((k, ri) => {
                  const v = d.values[k] ?? 0;
                  if (!v) return null;
                  const top = ri === 0 || keys.slice(keys.length - ri).every((kk) => !d.values[kk]);
                  return (
                    <div key={k} className={`w-full transition-opacity group-hover:opacity-80 ${top ? "rounded-t" : ""}`}
                      style={{ height: `${(v / max) * 100}%`, background: colors[keys.indexOf(k)] }} />
                  );
                })}
              </div>
            );
          })}
        </div>
        <div className="mt-1 flex gap-[2px] text-[10px] text-fg-muted">
          {data.map((d, i) => (
            <span key={d.label} className="flex-1 truncate text-center">{i % 2 === 0 ? d.label.slice(5) : ""}</span>
          ))}
        </div>
      </div>
    </div>
  );
}

/** Horizontal bars with labels and values; optional comparison tick (e.g. previous period). */
export function HBars({ rows, format = (n) => String(n), compareLabel }: {
  rows: { label: string; value: number; compare?: number; note?: string }[];
  format?: (n: number) => string; compareLabel?: string;
}) {
  const max = Math.max(1, ...rows.map((r) => Math.max(r.value, r.compare ?? 0)));
  return (
    <ul className="space-y-1.5">
      {rows.map((r) => (
        <li key={r.label} className="group grid grid-cols-[minmax(0,7rem)_1fr_auto] items-center gap-2 text-sm"
          title={`${r.label}: ${format(r.value)}${r.compare != null ? `\n${compareLabel ?? "previous"}: ${format(r.compare)}` : ""}${r.note ? `\n${r.note}` : ""}`}>
          <span className="truncate text-fg-muted">{r.label}</span>
          <span className="relative h-3">
            <span className="absolute inset-y-0 left-0 rounded-r bg-series-1 transition-opacity group-hover:opacity-80"
              style={{ width: `${(r.value / max) * 100}%` }} />
            {r.compare != null && (
              <span className="absolute -inset-y-0.5 w-0.5 rounded bg-fg" style={{ left: `calc(${(r.compare / max) * 100}% - 1px)` }} />
            )}
          </span>
          <span className="w-12 text-right tabular-nums">{format(r.value)}</span>
        </li>
      ))}
    </ul>
  );
}

/** P25–P75 range bars with a P50 tick, on one shared axis. */
export function RangeBars({ rows, unit }: { rows: { label: string; lo: number; mid: number; hi: number; n: number }[]; unit: string }) {
  const min = Math.min(...rows.map((r) => r.lo));
  const max = Math.max(...rows.map((r) => r.hi));
  const pad = (max - min) * 0.05 || 1;
  const x = (v: number) => ((v - (min - pad)) / (max - min + 2 * pad)) * 100;
  const k = (v: number) => `${Math.round(v / 1000)}k`;
  return (
    <div>
      <ul className="space-y-2">
        {rows.map((r) => (
          <li key={r.label} className="group grid grid-cols-[minmax(0,7rem)_1fr_auto] items-center gap-2 text-sm"
            title={`${r.label} (n=${r.n})\nP25 ${unit} ${r.lo.toLocaleString()}\nMedian ${unit} ${r.mid.toLocaleString()}\nP75 ${unit} ${r.hi.toLocaleString()}`}>
            <span className="truncate text-fg-muted">{r.label}</span>
            <span className="relative h-3 rounded bg-surface-2">
              <span className="absolute inset-y-0 rounded bg-series-1 transition-opacity group-hover:opacity-80"
                style={{ left: `${x(r.lo)}%`, width: `${x(r.hi) - x(r.lo)}%` }} />
              <span className="absolute -inset-y-1 w-0.5 rounded bg-fg" style={{ left: `calc(${x(r.mid)}% - 1px)` }} />
            </span>
            <span className="w-24 text-right text-xs tabular-nums text-fg-muted">{k(r.lo)}–{k(r.hi)}</span>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-fg-muted">Bar = P25–P75 of listed monthly salaries ({unit}); tick = median. Hover for exact values.</p>
    </div>
  );
}
