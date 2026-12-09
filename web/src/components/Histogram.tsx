import { formatCompact } from "../format";
import type { SimulationRun } from "../types";

const W = 720;
const H = 300;
const M = { top: 56, right: 12, bottom: 34, left: 48 };

export function Histogram({ run }: { run: SimulationRun }) {
  const edges = run.bin_edges;
  const counts = run.bin_counts;
  const markers = [run.outstanding_balance, run.covenant_line].filter(
    (v) => v > 0,
  );
  const lo = Math.min(edges[0], ...markers);
  const hi = Math.max(edges[edges.length - 1], ...markers);
  const span = hi - lo || 1;
  const plotW = W - M.left - M.right;
  const plotH = H - M.top - M.bottom;
  const baseline = M.top + plotH;
  const x = (v: number) => M.left + ((v - lo) / span) * plotW;
  const maxCount = Math.max(1, ...counts);
  const y = (count: number) => baseline - (count / maxCount) * plotH;
  const xTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + f * span);
  const yTicks = [0, Math.round(maxCount / 2), maxCount];

  // Put a marker's label on whichever side of its line has room.
  const side = (px: number) =>
    px > W - 160
      ? { anchor: "end" as const, dx: -5 }
      : { anchor: "start" as const, dx: 5 };

  const balanceX = x(run.outstanding_balance);
  const covenantX = x(run.covenant_line);
  const balanceSide = side(balanceX);
  const covenantSide = side(covenantX);
  const percentiles = [
    { name: "P10", value: run.p10 },
    { name: "P50", value: run.p50 },
    { name: "P90", value: run.p90 },
  ];

  return (
    <>
      <svg
        className="hist"
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Histogram of ${run.n_scenarios.toLocaleString()} simulated portfolio values`}
      >
        {yTicks.map((t, i) => (
          <g key={i}>
            <line
              className="hist-grid"
              x1={M.left}
              x2={W - M.right}
              y1={y(t)}
              y2={y(t)}
            />
            <text
              className="hist-label"
              x={M.left - 6}
              y={y(t) + 4}
              textAnchor="end"
            >
              {t.toLocaleString()}
            </text>
          </g>
        ))}

        {counts.map((count, i) => {
          const left = x(edges[i]);
          const right = x(edges[i + 1]);
          const below = edges[i + 1] <= run.covenant_line;
          return (
            <rect
              key={i}
              x={left}
              y={y(count)}
              width={Math.max(right - left - 1, 1)}
              height={baseline - y(count)}
              className={below ? "hist-bar below" : "hist-bar"}
            >
              <title>
                {`${count.toLocaleString()} futures between ${formatCompact(edges[i])} and ${formatCompact(edges[i + 1])}`}
              </title>
            </rect>
          );
        })}

        <line
          className="hist-axis"
          x1={M.left}
          x2={W - M.right}
          y1={baseline}
          y2={baseline}
        />
        {xTicks.map((t, i) => (
          <text
            key={i}
            className="hist-label"
            x={x(t)}
            y={baseline + 20}
            textAnchor={
              i === 0 ? "start" : i === xTicks.length - 1 ? "end" : "middle"
            }
          >
            {formatCompact(t)}
          </text>
        ))}

        {percentiles.map((p) => (
          <g key={p.name}>
            <line
              className="hist-line-pct"
              x1={x(p.value)}
              x2={x(p.value)}
              y1={38}
              y2={baseline}
            />
            <text
              className="hist-label"
              x={x(p.value)}
              y={48}
              textAnchor="middle"
            >
              {p.name}
            </text>
          </g>
        ))}

        {run.outstanding_balance > 0 && (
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
              {`Loan balance ${formatCompact(run.outstanding_balance)}`}
            </text>
          </g>
        )}

        {run.covenant_line > 0 && (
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
              {`${run.min_coverage_ratio.toFixed(2)}x covenant line ${formatCompact(run.covenant_line)}`}
            </text>
          </g>
        )}
      </svg>
      <p className="muted">
        Bar height is the number of simulated futures (out of{" "}
        {run.n_scenarios.toLocaleString()}) that ended in that dollar range. Red
        bars ended below the covenant line. The chart shows raw value, before
        the concentration caps; the covenant counts value after them, so some
        futures to the right of the line still breach.
      </p>
    </>
  );
}