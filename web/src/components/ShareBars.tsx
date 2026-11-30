import { formatMoney, formatPercent, label } from "../format";
import type { GroupShare } from "../types";

interface Props {
  title: string;
  groups: GroupShare[];
  cap: number; // fraction, e.g. 0.25 for a 25% cap
}

export function ShareBars({ title, groups, cap }: Props) {
  // Scale so the longest bar and the cap line both fit, with a little room.
  const max = Math.max(0.1, cap, ...groups.map((g) => g.share)) * 1.1;
  const position = (fraction: number) => `${(fraction / max) * 100}%`;

  return (
    <div>
      <h4>{title}</h4>
      <p className="muted">
        Dashed line: {formatPercent(cap)} cap. ▲ and red mark a share above it.
      </p>
      {groups.map((g) => {
        const over = g.share > cap;
        return (
          <div
            className="bar-row"
            key={g.name}
            title={`${g.case_count} cases, ${formatMoney(g.present_value)}`}
          >
            <div className="bar-name">{label(g.name)}</div>
            <div className="bar-track">
              <div
                className={over ? "bar over" : "bar"}
                style={{ width: position(g.share) }}
              />
              <div className="cap-line" style={{ left: position(cap) }} />
            </div>
            <div className="bar-value">
              {formatPercent(g.share)}
              {over ? " ▲" : ""}
            </div>
          </div>
        );
      })}
    </div>
  );
}