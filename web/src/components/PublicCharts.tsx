// Charts for the "Public data" page, drawn as plain SVG like the rest of the
// dashboard. They only draw numbers the API sends; nothing is calculated here
// except positions on the page.

const W = 720;

// ---------- model vs court data on one scale ----------

export interface DumbbellRow {
  label: string;
  model: number;
  public: number | null; // null: the court-data median was not reached
}

interface DumbbellProps {
  title: string;
  rows: DumbbellRow[];
  max: number;
  ticks: number[];
  format: (v: number) => string;
  gap: (model: number, pub: number) => string; // e.g. "model 8.9 months slower"
}

export function Dumbbell({ title, rows, max, ticks, format, gap }: DumbbellProps) {
  const M = { left: 100, right: 210, top: 30, row: 34 };
  const plotW = W - M.left - M.right;
  const H = M.top + rows.length * M.row + 24;
  const x = (v: number) => M.left + (Math.min(Math.max(v, 0), max) / max) * plotW;
  const bottom = M.top + rows.length * M.row;

  return (
    <svg className="pd-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title}>
      <text className="hist-label strong" x={0} y={14}>
        {title}
      </text>
      {ticks.map((t) => (
        <g key={t}>
          <line className="hist-grid" x1={x(t)} x2={x(t)} y1={M.top - 6} y2={bottom} />
          <text className="hist-label" x={x(t)} y={bottom + 16} textAnchor="middle">
            {format(t)}
          </text>
        </g>
      ))}
      {rows.map((r, i) => {
        const y = M.top + i * M.row + M.row / 2;
        const pub = r.public;
        const close = pub !== null && Math.abs(x(r.model) - x(pub)) < 34;
        return (
          <g key={r.label}>
            <text className="hist-label" x={0} y={y + 4}>
              {r.label}
            </text>
            {pub !== null && (
              <line className="pd-link" x1={x(r.model)} x2={x(pub)} y1={y} y2={y} />
            )}
            <rect
              className="pd-model"
              x={x(r.model) - 5}
              y={y - 5}
              width={10}
              height={10}
              transform={`rotate(45 ${x(r.model)} ${y})`}
            >
              <title>{`Model: ${format(r.model)}`}</title>
            </rect>
            <text className="hist-label pd-model-text" x={x(r.model)} y={y - 9} textAnchor="middle">
              {format(r.model)}
            </text>
            {pub !== null && (
              <>
                <circle className="pd-public" cx={x(pub)} cy={y} r={5}>
                  <title>{`Court data: ${format(pub)}`}</title>
                </circle>
                <text
                  className="hist-label pd-public-text"
                  x={x(pub)}
                  y={close ? y + 19 : y - 9}
                  textAnchor="middle"
                >
                  {format(pub)}
                </text>
              </>
            )}
            <text className="hist-label" x={W - M.right + 14} y={y + 4}>
              {pub === null ? "court median not reached" : gap(r.model, pub)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

// ---------- share of cases still open, by month ----------

export interface Series {
  label: string;
  months: number[];
  values: number[];
  kind: "public" | "model" | "other";
}

interface ShareOpenProps {
  title: string;
  series: Series[];
  band?: { months: number[]; low: number[]; high: number[] };
  marker?: number; // a month to mark, e.g. a case's age
  xLabel?: string; // under the axis
}

export function ShareOpenChart({ title, series, band, marker, xLabel }: ShareOpenProps) {
  const H = 280;
  const M = { top: 24, right: 16, bottom: 36, left: 48 };
  const plotW = W - M.left - M.right;
  const plotH = H - M.top - M.bottom;
  const x = (m: number) => M.left + (m / 60) * plotW;
  const y = (v: number) => M.top + (1 - v) * plotH;
  const path = (months: number[], values: number[]) =>
    months.map((m, i) => `${i === 0 ? "M" : "L"}${x(m).toFixed(1)},${y(values[i]).toFixed(1)}`).join(" ");
  const bandPath = band
    ? path(band.months, band.high) +
      " " +
      [...band.months]
        .reverse()
        .map((m, i) => `L${x(m).toFixed(1)},${y(band.low[band.low.length - 1 - i]).toFixed(1)}`)
        .join(" ") +
      " Z"
    : null;

  return (
    <svg className="pd-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title}>
      <text className="hist-label strong" x={M.left} y={14}>
        {title}
      </text>
      {[0, 0.25, 0.5, 0.75, 1].map((t) => (
        <g key={t}>
          <line className="hist-grid" x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} />
          <text className="hist-label" x={M.left - 6} y={y(t) + 4} textAnchor="end">
            {`${Math.round(t * 100)}%`}
          </text>
        </g>
      ))}
      {[0, 12, 24, 36, 48, 60].map((m) => (
        <text key={m} className="hist-label" x={x(m)} y={H - 18} textAnchor="middle">
          {m}
        </text>
      ))}
      <text className="hist-label" x={M.left + plotW / 2} y={H - 3} textAnchor="middle">
        {xLabel ?? "months since filing"}
      </text>
      {bandPath && <path className="pd-band" d={bandPath} />}
      {marker !== undefined && (
        <line className="hist-line-pct" x1={x(marker)} x2={x(marker)} y1={M.top} y2={M.top + plotH} />
      )}
      {series.map((s) => (
        <path key={s.label} className={`pd-line ${s.kind}`} d={path(s.months, s.values)}>
          <title>{s.label}</title>
        </path>
      ))}
    </svg>
  );
}

// ---------- the MDL map ----------

export interface MapPoint {
  id: string;
  name: string;
  open3: number; // share still open at 3 years
  recovery: number; // recovery so far
  cases: number;
  paper: boolean; // mostly paper closures
}

interface MapProps {
  points: MapPoint[];
  model: { open3: number; recovery: number };
  selected: string | null;
  onSelect: (id: string) => void;
}

export function MdlMap({ points, model, selected, onSelect }: MapProps) {
  const H = 380;
  const M = { top: 26, right: 16, bottom: 52, left: 48 };
  const plotW = W - M.left - M.right;
  const plotH = H - M.top - M.bottom;
  const x = (v: number) => M.left + ((v * 100 + 5) / 110) * plotW;
  const y = (v: number) => M.top + (1 - (v * 100 + 5) / 110) * plotH;
  const biggest = Math.max(1, ...points.map((p) => p.cases));
  const radius = (cases: number) => 4 + 22 * Math.sqrt(cases / biggest);
  const ordered = [...points].sort((a, b) => b.cases - a.cases);

  // Name the largest MDLs where a label fits without covering another label.
  const placed: { x0: number; y0: number; x1: number; y1: number }[] = [
    { x0: x(model.open3) - 50, y0: y(model.recovery) - 8, x1: x(model.open3) + 8, y1: y(model.recovery) + 8 },
  ];
  const labels: { id: string; x: number; y: number; anchor: "start" | "end"; text: string }[] = [];
  for (const p of ordered.slice(0, 10)) {
    const r = radius(p.cases);
    const w = p.name.length * 6.2;
    for (const [dx, anchor] of [
      [r + 4, "start"],
      [-r - 4, "end"],
    ] as const) {
      const lx = x(p.open3) + dx;
      const box = { x0: anchor === "start" ? lx : lx - w, y0: y(p.recovery) - 6, x1: anchor === "start" ? lx + w : lx, y1: y(p.recovery) + 6 };
      const fits = box.x0 > M.left && box.x1 < W - M.right;
      const clear = placed.every((b) => box.x1 < b.x0 || b.x1 < box.x0 || box.y1 < b.y0 || b.y1 < box.y0);
      if (fits && clear) {
        placed.push(box);
        labels.push({ id: p.id, x: lx, y: y(p.recovery) + 4, anchor, text: p.name });
        break;
      }
    }
  }

  return (
    <svg className="pd-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Each large MDL by speed and recovery">
      {[0, 0.25, 0.5, 0.75, 1].map((t) => (
        <g key={t}>
          <line className="hist-grid" x1={x(t)} x2={x(t)} y1={M.top} y2={M.top + plotH} />
          <line className="hist-grid" x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} />
          <text className="hist-label" x={x(t)} y={M.top + plotH + 16} textAnchor="middle">
            {`${t * 100}%`}
          </text>
          <text className="hist-label" x={M.left - 6} y={y(t) + 4} textAnchor="end">
            {`${t * 100}%`}
          </text>
        </g>
      ))}
      <text className="hist-label" x={M.left + plotW / 2} y={H - 4} textAnchor="middle">
        Share still open at 3 years (slower to the right)
      </text>
      <text className="hist-label" x={2} y={12}>
        Recovery so far
      </text>
      <text className="hist-label pd-corner" x={x(0)} y={M.top - 6}>Fast, paid</text>
      <text className="hist-label pd-corner" x={x(1)} y={M.top - 6} textAnchor="end">Slow, paying</text>
      <text className="hist-label pd-corner" x={x(0)} y={M.top + plotH + 32}>Fast, little paid</text>
      <text className="hist-label pd-corner" x={x(1)} y={M.top + plotH + 32} textAnchor="end">Stuck, little paid</text>
      {ordered.map((p) => (
        <circle
          key={p.id}
          className={`pd-bubble${p.paper ? " paper" : ""}${p.id === selected ? " selected" : ""}`}
          cx={x(p.open3)}
          cy={y(p.recovery)}
          r={radius(p.cases)}
          onClick={() => onSelect(p.id)}
        >
          <title>
            {`${p.name}: ${p.cases.toLocaleString()} cases, ${Math.round(p.open3 * 100)}% open at 3 years, ` +
              `${Math.round(p.recovery * 100)}% recovered${p.paper ? " (mostly paper closures)" : ""}`}
          </title>
        </circle>
      ))}
      {labels.map((l) => (
        <text key={l.id} className="hist-label" x={l.x} y={l.y} textAnchor={l.anchor}>
          {l.text}
        </text>
      ))}
      <rect
        className="pd-model"
        x={x(model.open3) - 6}
        y={y(model.recovery) - 6}
        width={12}
        height={12}
        transform={`rotate(45 ${x(model.open3)} ${y(model.recovery)})`}
      >
        <title>{`Model: ${Math.round(model.open3 * 100)}% open at 3 years, ${Math.round(model.recovery * 100)}% recovery`}</title>
      </rect>
      <text className="hist-label pd-model-text strong" x={x(model.open3) - 10} y={y(model.recovery) + 4} textAnchor="end">
        Model
      </text>
    </svg>
  );
}
