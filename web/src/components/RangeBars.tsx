import { formatCompact } from "../format";
import type { SimulationRun } from "../types";

export interface RangeRow {
  key: string;
  label: string;
  run: SimulationRun;
}

interface Props {
  rows: RangeRow[];
  selected: string;
}

const W = 720;
const LABEL_W = 96;
const RIGHT = 60;
const ROW_H = 40;
const TOP = 44;
const BOTTOM = 30;

export function RangeBars({ rows, selected }: Props) {
  if (rows.length === 0) return null;

  const first = rows[0].run;
  const markers = [first.outstanding_balance, first.covenant_line].filter(
    (v) => v > 0,
  );
  const rawLo = Math.min(...rows.map((r) => r.run.p10), ...markers);
  const rawHi = Math.max(...rows.map((r) => r.run.p90), ...markers);
  const pad = (rawHi - rawLo) * 0.08 || 1;
  const lo = Math.max(rawLo - pad, 0);
  const hi = rawHi + pad;
  const span = hi - lo || 1;

  const x0 = LABEL_W + 40;
  const x1 = W - RIGHT;
  const x = (v: number) => x0 + ((v - lo) / span) * (x1 - x0);
  const baseline = TOP + rows.length * ROW_H;
  const H = baseline + BOTTOM;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + f * span);

  // Put a marker's label on whichever side of its line has room.
  const side = (px: number) =>
    px > W - 190
      ? { anchor: "end" as const, dx: -5 }
      : { anchor: "start" as const, dx: 5 };

  const balanceX = x(first.outstanding_balance);
  const covenantX = x(first.covenant_line);
  const balanceSide = side(balanceX);
  const covenantSide = side(covenantX);

  return (
    <>
      <svg
        className="hist"
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label="Range of simulated portfolio values for each correlation setting"
      >
        <line
          className="hist-axis"
          x1={x0}
          x2={x1}
          y1={baseline}
          y2={baseline}
        />
        {ticks.map((t, i) => (
          <text
            key={i}
            className="hist-label"
            x={x(t)}
            y={baseline + 20}
            textAnchor={
              i === 0 ? "start" : i === ticks.length - 1 ? "end" : "middle"
            }
          >
            {formatCompact(t)}
          </text>
        ))}

        {first.outstanding_balance > 0 && (
          <g>
            <line
              className="hist-line-balance"
              x1={balanceX}
              x2={balanceX}
              y1={4}
              y2={baseline}
            />
            <text
              className="hist-label"
              x={balanceX}
              dx={balanceSide.dx}
              y={14}
              textAnchor={balanceSide.anchor}
            >
              {`Loan balance ${formatCompact(first.outstanding_balance)}`}
            </text>
          </g>
        )}

        {first.covenant_line > 0 && (
          <g>
            <line
              className="hist-line-covenant"
              x1={covenantX}
              x2={covenantX}
              y1={18}
              y2={baseline}
            />
            <text
              className="hist-label"
              x={covenantX}
              dx={covenantSide.dx}
              y={28}
              textAnchor={covenantSide.anchor}
            >
              {`${first.min_coverage_ratio.toFixed(2)}x covenant line ${formatCompact(first.covenant_line)}`}
            </text>
          </g>
        )}

        {rows.map((r, i) => {
          const cy = TOP + i * ROW_H + ROW_H / 2;
          const isSelected = r.key === selected;
          const left = x(r.run.p10);
          const right = x(r.run.p90);
          return (
            <g key={r.key}>
              <text
                className={isSelected ? "hist-label strong" : "hist-label"}
                x={0}
                y={cy + 4}
              >
                {r.label}
              </text>
              <rect
                className={isSelected ? "range-bar selected" : "range-bar"}
                x={left}
                y={cy - 9}
                width={Math.max(right - left, 2)}
                height={18}
                rx={3}
              >
                <title>
                  {`${r.label}: the middle 80% of futures ended between ${formatCompact(r.run.p10)} and ${formatCompact(r.run.p90)}; typical ${formatCompact(r.run.p50)}`}
                </title>
              </rect>
              <line
                className="range-median"
                x1={x(r.run.p50)}
                x2={x(r.run.p50)}
                y1={cy - 9}
                y2={cy + 9}
              />
              <text
                className="hist-label"
                x={left - 6}
                y={cy + 4}
                textAnchor="end"
              >
                {formatCompact(r.run.p10)}
              </text>
              <text
                className="hist-label"
                x={right + 6}
                y={cy + 4}
                textAnchor="start"
              >
                {formatCompact(r.run.p90)}
              </text>
            </g>
          );
        })}
      </svg>
      <p className="muted">
        Each bar spans the middle 80% of simulated futures (10th to 90th
        percentile). The white tick is the typical outcome (the median).
      </p>
    </>
  );
}