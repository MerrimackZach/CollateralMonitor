import { fmtDate, plural } from "../pipelineText";
import type { LastRun } from "../types";

const pill = (label: string) => `trk-pill ${label.toLowerCase().replace(/ /g, "-")}`;

interface Props {
  notice: LastRun;
  onDismiss: () => void;
  holdings: Record<string, number>; // the chosen firm's share of value in each MDL it holds
  firmName: string | null;
}

// The notification after a refresh finds new JPML reports: which MDLs changed label or lane.
export function UpdateNote({ notice, onDismiss, holdings, firmName }: Props) {
  const held = notice.changes.filter((c) => holdings[c.mdl] !== undefined);
  return (
    <div className="pl-note" role="status">
      <span className="pl-note-dot" />
      <div className="pl-note-body">
        <div>
          <b>
            New JPML report{notice.new_reports.length > 1 ? "s" : ""}: {notice.new_reports.map(fmtDate).join(", ")}
          </b>
          <span className="pl-note-sum">
            {" "}· {plural(notice.changes.length, "MDL")} changed label or lane
            {held.length > 0 && firmName ? `, ${held.length} ${firmName} holds` : ""}
          </span>
        </div>
        {notice.changes.length === 0 ? (
          <div className="pl-note-line">No labels or lanes changed: the new counts kept every MDL where it was.</div>
        ) : (
          notice.changes.map((c) => (
            <div key={c.mdl} className="pl-note-line">
              {c.mdl} {c.name}{" "}
              {c.label_from === null ? (
                <>
                  now tracked: <span className={pill(c.label_to)}>{c.label_to}</span>
                </>
              ) : c.label_from !== c.label_to ? (
                <>
                  <span className={pill(c.label_from)}>{c.label_from}</span> →{" "}
                  <span className={pill(c.label_to)}>{c.label_to}</span>
                </>
              ) : null}
              {c.lane_from !== null && c.lane_from !== c.lane_to && (
                <span className="pl-note-lane"> · lane {c.lane_from} → {c.lane_to}</span>
              )}
              {holdings[c.mdl] !== undefined && (
                <span className="pl-note-held"> · {firmName} holds {(holdings[c.mdl] * 100).toFixed(1)}%</span>
              )}
            </div>
          ))
        )}
      </div>
      <button className="pl-note-x" onClick={onDismiss}>
        Dismiss
      </button>
    </div>
  );
}
