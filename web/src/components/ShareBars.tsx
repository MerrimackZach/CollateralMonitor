import { formatMoney, formatPercent, label } from "../format";
import type { GroupShare } from "../types";

interface Props {
  title: string;
  groups: GroupShare[]; // each group carries its own cap and over_cap from the API
}

// The distinct caps in this chart, ignoring groups with no cap.
function distinctCaps(groups: GroupShare[]): number[] {
  const caps = groups
    .map((g) => g.cap)
    .filter((cap): cap is number => cap !== null);
  return [...new Set(caps)];
}

function caption(caps: number[]): string {
  if (caps.length === 0) return "No cap applies to these groups.";
  if (caps.length === 1) {
    return `Dashed line: ${formatPercent(caps[0])} cap. ▲ and red mark a share above it.`;
  }
  return "Dashed lines: each group's own cap. ▲ and red mark a share above it.";
}

export function ShareBars({ title, groups }: Props) {
  const caps = distinctCaps(groups);
  // Scale so the longest bar and every cap line fit, with a little room.
  const max = Math.max(0.1, ...caps, ...groups.map((g) => g.share)) * 1.1;
  const position = (fraction: number) => `${(fraction / max) * 100}%`;

  return (
    <div>
      <h4>{title}</h4>
      <p className="muted">{caption(caps)}</p>
      {groups.map((g) => (
        <div
          className="bar-row"
          key={g.name}
          title={`${g.case_count} cases, ${formatMoney(g.present_value)}`}
        >
          <div className="bar-name">{label(g.name)}</div>
          <div className="bar-track">
            <div
              className={g.over_cap ? "bar over" : "bar"}
              style={{ width: position(g.share) }}
            />
            {g.cap !== null && (
              <div className="cap-line" style={{ left: position(g.cap) }} />
            )}
          </div>
          <div className="bar-value">
            {formatPercent(g.share)}
            {g.over_cap ? " ▲" : ""}
          </div>
        </div>
      ))}
    </div>
  );
}
