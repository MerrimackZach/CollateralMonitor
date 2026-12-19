import { useEffect, useMemo, useRef, useState } from "react";
import { AUTO_CHECK_HOURS, checkedAt, fmtDate, nextReport, plural } from "../pipelineText";
import { ringShape } from "../ringShape";
import type { PipelineSource } from "../types";
import type { PipelineView } from "../usePipeline";

// The refresh ring in the top right corner of every tab. Colored arcs are the data
// sources, gray arcs are the pages, and each ribbon runs from a source to a page it
// feeds. It spins and fills with color as a refresh runs; clicking it opens the details.

const PAGES = ["MDL tracker", "Compare a case", "Public data report", "Borrowing base"];
const STEPS = ["Checking the JPML site", "Downloading", "Reading and checking", "Recomputing"];
const STATUS_WORDS: Record<PipelineSource["status"], string> = {
  fresh: "up to date",
  aging: "getting old",
  stale: "out of date",
  reference: "doesn't change",
  live: "live",
};

interface RingProps {
  sources: PipelineSource[];
  size: number;
  step: number | null; // the refresh step in progress, or null when nothing is running
  traced?: string | null; // light up only this source's ribbons
}

function Ring({ sources, size, step, traced = null }: RingProps) {
  const { arcs, ribbons } = useMemo(() => ringShape(sources, PAGES), [sources]);
  const filled = step === null ? ribbons.length : Math.round(((step + 0.5) / STEPS.length) * ribbons.length);
  return (
    <svg className={`ring${step !== null ? " busy" : ""}`} width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <g>
        {ribbons.map((r, i) => (
          <path key={r.key} d={r.d} className={`ring-ribbon src-${r.source}`}
            opacity={i >= filled || (traced !== null && traced !== r.source) ? 0.12 : 0.78} />
        ))}
        {arcs.map((a) => (
          <path key={a.key} d={a.d} className={`ring-arc ${a.source ? `src-${a.source}` : "page"}`}
            opacity={traced !== null && a.source !== null && traced !== a.source ? 0.25 : 1} />
        ))}
      </g>
    </svg>
  );
}

// What the corner says: a short status, a smaller second line, and how worried to look.
function summary(view: PipelineView): { label: string; detail: string; tone: "ok" | "busy" | "warn" | "bad" } {
  const { info, error, running, notice } = view;
  if (error) return { label: "Can't check the data", detail: "The API didn't respond", tone: "bad" };
  if (!info) return { label: "Loading", detail: "Reading the sources", tone: "busy" };
  const { refresh, sources } = info;
  if (running) return { label: "Refreshing", detail: STEPS[Math.min(refresh.step, STEPS.length - 1)], tone: "busy" };
  const report = fmtDate(sources.find((s) => s.id === "jpml")?.as_of);
  if (refresh.status === "error" || (refresh.status === "idle" && refresh.last_run?.status === "error")) {
    return { label: "Refresh failed", detail: `Still using the ${report} report`, tone: "bad" };
  }
  if (!refresh.checked_at) return { label: "Not checked yet", detail: `Using the ${report} report`, tone: "warn" };
  const checked = `Checked ${checkedAt(refresh.checked_at)}`;
  const stale = sources.filter((s) => s.status === "stale");
  if (stale.length > 0) return { label: `${plural(stale.length, "source")} out of date`, detail: checked, tone: "bad" };
  const aging = sources.filter((s) => s.status === "aging");
  if (aging.length > 0) return { label: `${plural(aging.length, "source")} getting old`, detail: checked, tone: "warn" };
  if (notice) return { label: "New data added", detail: `${report} report`, tone: "ok" };
  return { label: "Up to date", detail: checked, tone: "ok" };
}

export function DataRing({ view }: { view: PipelineView }) {
  const { info, error, running, refresh } = view;
  const [open, setOpen] = useState(false);
  const [traced, setTraced] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);

  // Close the details with Escape, or by clicking anywhere else.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    const onPointer = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  const { label, detail, tone } = summary(view);
  const sources = info?.sources ?? [];
  const step = running && info ? Math.min(info.refresh.step, STEPS.length - 1) : null;
  const failed = info?.refresh.status === "error" ? info.refresh.message : null;

  return (
    <div className="ring-box" ref={box}>
      <button className="ring-corner" aria-expanded={open} aria-controls="ring-panel" onClick={() => setOpen(!open)}>
        <span className="ring-words" aria-live="polite">
          <span className={`ring-label ${tone}`}>{label}</span>
          <span className="ring-detail">{detail}</span>
        </span>
        <Ring sources={sources} size={56} step={step} />
      </button>

      {open && (
        <div className="ring-panel" id="ring-panel" role="region" aria-label="Data sources">
          <div className="ring-panel-row">
            <Ring sources={sources} size={184} step={step} traced={traced} />
            <ul className="ring-sources">
              {sources.map((s) => (
                <li key={s.id} onMouseEnter={() => setTraced(s.id)} onMouseLeave={() => setTraced(null)}>
                  <span className={`ring-swatch src-${s.id}`} />
                  <span>
                    <b>{s.name}</b> <span className={`ring-status ${s.status}`}>{STATUS_WORDS[s.status]}</span>
                    <span className="ring-detail">
                      {s.count}
                      {s.detail ? ` · ${s.detail}` : ""}
                      {s.as_of && s.status !== "live" ? ` · as of ${fmtDate(s.as_of)}` : ""}
                    </span>
                  </span>
                </li>
              ))}
              <li>
                <span className="ring-swatch page" />
                <span>The gray arcs are your pages</span>
              </li>
            </ul>
          </div>
          {(error ?? failed) && <p className="error">{error ?? failed}</p>}
          <div className="ring-foot">
            <span className="ring-detail">
              Next JPML report expected {nextReport(sources.find((s) => s.id === "jpml")?.as_of)}. Checks itself
              when you open the site after {AUTO_CHECK_HOURS} hours.
            </span>
            <button className="ring-refresh" onClick={refresh} disabled={running}>
              {running ? "Refreshing" : "Refresh now"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
