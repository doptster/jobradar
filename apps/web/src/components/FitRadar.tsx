// Radar of the fit parts for 2-3 jobs (Compare page). Pure SVG, no client JS.
// Colours: categorical slots 1-3, validated all-pairs in light and dark (see globals.css).
// Each job also has its own marker shape, so identity never rests on colour alone;
// the table under the chart is the exact-numbers view.

export type RadarSeries = { name: string; values: (number | null | undefined)[] };

const W = 440, H = 330, CX = W / 2, CY = H / 2 + 4, R = 112;
const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)"];
const SHAPES = ["circle", "square", "triangle"] as const;

// Markers of jobs that score (nearly) the same on a part would hide each other:
// spread them sideways across the spoke so every job's shape stays visible.
const spread = (series: RadarSeries[], i: number, si: number) => {
  const v = (k: number) => Math.max(0, Math.min(1, series[k].values[i] ?? 0));
  const same = series.map((_, k) => k).filter((k) => Math.abs(v(k) - v(si)) < 0.04);
  return same.length < 2 ? 0 : (same.indexOf(si) - (same.length - 1) / 2) * 10;
};

const pt = (i: number, n: number, v: number) => {
  const a = -Math.PI / 2 + (2 * Math.PI * i) / n;
  return [CX + Math.cos(a) * R * v, CY + Math.sin(a) * R * v] as const;
};

function Marker({ shape, x, y, color }: { shape: (typeof SHAPES)[number]; x: number; y: number; color: string }) {
  const ring = { stroke: "var(--surface)", strokeWidth: 2, fill: color };
  if (shape === "square") return <rect x={x - 4.5} y={y - 4.5} width={9} height={9} rx={1.5} {...ring} />;
  if (shape === "triangle") return <path d={`M${x},${y - 6} L${x + 5.5},${y + 4} L${x - 5.5},${y + 4} Z`} {...ring} />;
  return <circle cx={x} cy={y} r={4.5} {...ring} />;
}

export function LegendShape({ i }: { i: number }) {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden className="shrink-0">
      <Marker shape={SHAPES[i]} x={7} y={7.5} color={SERIES[i]} />
    </svg>
  );
}

export function FitRadar({ axes, series }: { axes: string[]; series: RadarSeries[] }) {
  const n = axes.length;
  const label = series.map((s) => `${s.name}: ${axes.map((a, i) => `${a} ${s.values[i] == null ? "n/a" : Math.round((s.values[i] as number) * 100)}`).join(", ")}`).join(". ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full max-w-[440px]" role="img" aria-label={`Fit parts, 0 to 100. ${label}`}>
      {[0.25, 0.5, 0.75, 1].map((r) => (
        <polygon key={r} points={axes.map((_, i) => pt(i, n, r).join(",")).join(" ")} fill="none" stroke="var(--grid)" strokeWidth={1} />
      ))}
      {axes.map((a, i) => {
        const [x, y] = pt(i, n, 1);
        const [lx, ly] = pt(i, n, 1.14);
        const anchor = Math.abs(lx - CX) < 8 ? "middle" : lx > CX ? "start" : "end";
        return (
          <g key={a}>
            <line x1={CX} y1={CY} x2={x} y2={y} stroke="var(--grid)" strokeWidth={1} />
            <text x={lx} y={ly + 4} textAnchor={anchor} fontSize={12} fill="var(--fg-muted)">{a}</text>
          </g>
        );
      })}
      <text x={CX + 3} y={CY - R * 0.5 + 3} fontSize={10} fill="var(--fg-muted)">50</text>
      {series.map((s, si) => {
        const pts = s.values.map((v, i) => pt(i, n, Math.max(0, Math.min(1, v ?? 0))));
        return (
          <g key={si}>
            <polygon points={pts.map((p) => p.join(",")).join(" ")} fill={SERIES[si]} fillOpacity={0.1} stroke={SERIES[si]} strokeWidth={2} strokeLinejoin="round" />
            {pts.map(([px, py], i) => {
              const a = -Math.PI / 2 + (2 * Math.PI * i) / n, d = spread(series, i, si);
              const x = px - Math.sin(a) * d, y = py + Math.cos(a) * d;
              return (
              <g key={i}>
                <Marker shape={SHAPES[si]} x={x} y={y} color={SERIES[si]} />
                <circle cx={x} cy={y} r={12} fill="transparent">
                  <title>{`${s.name}: ${axes[i]} ${s.values[i] == null ? "n/a" : Math.round((s.values[i] as number) * 100)}`}</title>
                </circle>
              </g>
              );
            })}
          </g>
        );
      })}
    </svg>
  );
}
