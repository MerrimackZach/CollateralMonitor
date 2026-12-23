// A tornado chart: one row per input, a bar from its "worse" value to its "better" value,
// with today's value as a vertical line. Rows come sorted widest first, so the input that moves
// the result most sits at the top. Values are labelled at both ends, so color is never the only cue.

export interface TornadoRow {
  key: string;
  label: string;
  worse: number;
  better: number;
  worseLabel: string; // what "worse" means for this input, for the hover text
  betterLabel: string;
}

interface Props {
  rows: TornadoRow[];
  today: number;
  format: (v: number) => string;
  ariaLabel: string;
}

const W = 720;
const LABEL_W = 120;
const RIGHT = 70;
const ROW_H = 38;
const TOP = 26;
const BOTTOM = 10;

export function Tornado({ rows, today, format, ariaLabel }: Props) {
  if (rows.length === 0) return null;
  const values = [today, ...rows.flatMap((r) => [r.worse, r.better])];
  const rawLo = Math.min(...values);
  const rawHi = Math.max(...values);
  const pad = (rawHi - rawLo) * 0.06 || Math.abs(today) * 0.05 || 1;
  const lo = rawLo - pad;
  const hi = rawHi + pad;
  const x0 = LABEL_W + 60;
  const x1 = W - RIGHT;
  const x = (v: number) => x0 + ((v - lo) / (hi - lo)) * (x1 - x0);
  const H = TOP + rows.length * ROW_H + BOTTOM;
  const todayX = x(today);

  return (
    <svg className="hist tornado" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={ariaLabel}>
      <line className="tornado-today" x1={todayX} x2={todayX} y1={TOP - 8} y2={H - BOTTOM} />
      <text className="hist-label" x={todayX} y={TOP - 12} textAnchor="middle">
        {`Today ${format(today)}`}
      </text>
      {rows.map((r, i) => {
        const cy = TOP + i * ROW_H + ROW_H / 2;
        const wx = x(r.worse);
        const bx = x(r.better);
        const flat = Math.abs(wx - bx) < 1; // the input doesn't move this result
        // Each value's label goes on the outside of its end of the bar.
        const worseLeft = wx <= bx;
        return (
          <g key={r.key}>
            <title>{`${r.label}. Worse (${r.worseLabel}): ${format(r.worse)}. Better (${r.betterLabel}): ${format(r.better)}.`}</title>
            <text className="hist-label strong" x={0} y={cy + 4}>
              {r.label}
            </text>
            {flat ? (
              <text className="hist-label" x={todayX + 8} y={cy + 4}>
                no change
              </text>
            ) : (
              <>
                <rect className="tornado-worse" x={Math.min(wx, todayX)} y={cy - 9}
                  width={Math.max(Math.abs(todayX - wx), 1)} height={18} rx={3} />
                <rect className="tornado-better" x={Math.min(bx, todayX)} y={cy - 9}
                  width={Math.max(Math.abs(todayX - bx), 1)} height={18} rx={3} />
                <text className="hist-label" x={wx + (worseLeft ? -6 : 6)} y={cy + 4}
                  textAnchor={worseLeft ? "end" : "start"}>
                  {format(r.worse)}
                </text>
                <text className="hist-label" x={bx + (worseLeft ? 6 : -6)} y={cy + 4}
                  textAnchor={worseLeft ? "start" : "end"}>
                  {format(r.better)}
                </text>
              </>
            )}
          </g>
        );
      })}
    </svg>
  );
}
