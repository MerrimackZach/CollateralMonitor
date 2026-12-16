import { useCallback, useEffect, useRef, useState } from "react";
import { getPipeline, startRefresh } from "../api";
import type { LastRun, Pipeline, PipelineSource } from "../types";

// The neon "data pipeline" panel (MDL tracker step 5b): where every number on the
// dashboard comes from, how fresh each source is, and the real Refresh.
// GET /public/pipeline gives the sources and refresh state; POST .../refresh starts
// one. While it runs, this polls GET and the bar follows the API's real progress.

const W = 680;
const H = 300;
const PX = 224; // the pipeline box in the middle: wide enough for its longest line
const PW = 232;
const PY = 118;
const PH = 64;
const OUT_X = 506;
const OUTPUTS = [
  { name: "MDL tracker", y: 55 },
  { name: "Compare a case", y: 120 },
  { name: "Public data report", y: 185 },
  { name: "Borrowing base", y: 250 },
];
const SOURCE_Y = [40, 95, 150, 205, 260];
const COLOR: Record<string, string> = {
  jpml: "#b388ff",
  idb: "#2bb8ff",
  tables: "#2bb8ff",
  courts: "#8fa0d6",
  demo: "#2effb4",
};
const RING: Record<string, string> = {
  fresh: "#2effb4",
  live: "#2effb4",
  reference: "#2effb4",
  aging: "#ffc15e",
  stale: "#ff6b5a",
};
const POLL_MS = 700;
const AUTO_CHECK_HOURS = 24;
const PULSE = 26; // length of a light pulse, in SVG units
const STEP_NAMES = ["checking jpml.uscourts.gov", "downloading", "reading and checking", "recomputing"];
const DISMISSED_KEY = "pl-dismissed-run"; // the finished_at of the last notification you dismissed

// Browser storage can be missing or blocked; the notification then just reappears on reload.
function readDismissed(): string | null {
  try {
    return window.localStorage.getItem(DISMISSED_KEY);
  } catch {
    return null;
  }
}

function saveDismissed(value: string): void {
  try {
    window.localStorage.setItem(DISMISSED_KEY, value);
  } catch {
    // ignore: nothing to keep it in
  }
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

const fmtDate = (iso: string | null | undefined) =>
  iso ? new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : "unknown";

// "today, 2:11 PM", "yesterday, 9:05 AM" or "Dec 14, 2:11 PM", in the viewer's time zone.
function checkedAt(iso: string | null | undefined): string {
  if (!iso) return "never";
  const when = new Date(iso);
  const time = when.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  const day = (d: Date) => d.toDateString();
  const today = new Date();
  const yesterday = new Date(today.getTime() - 86_400_000);
  if (day(when) === day(today)) return `today, ${time}`;
  if (day(when) === day(yesterday)) return `yesterday, ${time}`;
  return `${when.toLocaleDateString("en-US", { month: "short", day: "numeric" })}, ${time}`;
}

// The JPML posts reports on the first business day of each month: the first weekday of
// the month after the newest report, skipping New Year's Day. An estimate, so "expected".
function nextReport(iso: string | null | undefined): string {
  if (!iso) return "unknown";
  const newest = new Date(`${iso.slice(0, 10)}T12:00:00`);
  const d = new Date(newest.getFullYear(), newest.getMonth() + 1, 1, 12);
  while (d.getDay() === 0 || d.getDay() === 6 || (d.getMonth() === 0 && d.getDate() === 1)) {
    d.setDate(d.getDate() + 1);
  }
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

const BEND = (176 + PX) / 2; // where the curves from the sources bend
const sourcePath = (y: number) => `M176,${y} C${BEND},${y} ${BEND},${PY + PH / 2} ${PX},${PY + PH / 2}`;
const outputPath = (y: number) =>
  `M${PX + PW},${PY + PH / 2} C${PX + PW + 44},${PY + PH / 2} ${PX + PW + 44},${y} ${OUT_X},${y}`;

interface Lane {
  d: string;
  color: string;
  source?: string; // the source a lane starts from
  output?: string; // the view a lane ends at
}

interface Props {
  onRefreshed: () => void; // reload the tracker table after new data
  onChanges: (mdls: string[]) => void; // MDLs to mark in the table while the notification is up
  holdings: Record<string, number>; // the chosen firm's share of value in each MDL it holds
  firmName: string | null;
}

export function DataPipeline({ onRefreshed, onChanges, holdings, firmName }: Props) {
  const [info, setInfo] = useState<Pipeline | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [dismissed, setDismissed] = useState<string | null>(readDismissed);
  const [traced, setTraced] = useState<string | null>(null);
  const beams = useRef<(SVGPathElement | null)[]>([]);
  const autoChecked = useRef(false);

  const refresh = useCallback(() => {
    startRefresh()
      .then(() => setRunning(true))
      .catch((e: Error) => setError(e.message));
  }, []);

  // First load; refresh by itself if the last check is over a day old.
  useEffect(() => {
    let cancelled = false;
    getPipeline()
      .then((p) => {
        if (cancelled) return;
        setInfo(p);
        if (p.refresh.status === "running") setRunning(true);
        const last = p.refresh.checked_at ? new Date(p.refresh.checked_at).getTime() : 0;
        if (!autoChecked.current && Date.now() - last > AUTO_CHECK_HOURS * 3600_000 && p.refresh.status !== "running") {
          autoChecked.current = true;
          refresh();
        }
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  // While a refresh runs, ask for progress every POLL_MS.
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      getPipeline()
        .then((p) => {
          setInfo(p);
          if (p.refresh.status !== "running") {
            setRunning(false);
            if (p.refresh.status === "done" && p.refresh.new_reports.length > 0) onRefreshed();
          }
        })
        .catch((e: Error) => setError(e.message));
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [running, onRefreshed]);

  const sources = info?.sources ?? [];
  const lanes: Lane[] = [
    ...sources.map((s, i) => ({ d: sourcePath(SOURCE_Y[i]), color: COLOR[s.id] ?? "#2bb8ff", source: s.id })),
    ...OUTPUTS.map((o) => ({ d: outputPath(o.y), color: "#2bb8ff", output: o.name })),
  ];

  // The light pulses: moved by an animation loop, outside React, so nothing re-renders.
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const offsets = lanes.map(() => Math.random() * 300);
    const speeds = lanes.map(() => 1.1 + Math.random() * 0.5);
    let frame = 0;
    const tick = () => {
      beams.current.forEach((path, i) => {
        if (!path) return;
        const length = path.getTotalLength();
        const fast = running && (lanes[i]?.source === "jpml" || lanes[i]?.output);
        offsets[i] = (offsets[i] + speeds[i] * (fast ? 4.5 : 1)) % (length + PULSE);
        const dash = `${PULSE} ${length}`;
        const offset = String(-(offsets[i] - PULSE));
        path.parentElement?.querySelectorAll<SVGPathElement>(".pl-beam").forEach((b) => {
          b.setAttribute("stroke-dasharray", dash);
          b.setAttribute("stroke-dashoffset", offset);
        });
      });
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
    // lanes only changes when the sources arrive; running changes the speed
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sources.length, running]);

  // The notification: the last run added reports, and you haven't dismissed it yet.
  const lastRun: LastRun | null = info?.refresh.last_run ?? null;
  const notice = lastRun && lastRun.status === "done" && lastRun.new_reports.length > 0
    && lastRun.finished_at !== dismissed ? lastRun : null;
  const changedKey = notice ? notice.changes.map((c) => c.mdl).join(",") : "";
  useEffect(() => {
    onChanges(changedKey ? changedKey.split(",") : []);
  }, [changedKey, onChanges]);

  const dismiss = () => {
    if (!notice) return;
    saveDismissed(notice.finished_at);
    setDismissed(notice.finished_at);
  };

  if (error && !info) return <p className="error">Could not load the data pipeline: {error}</p>;
  if (!info) return null;

  const state = info.refresh;
  const jpml = sources.find((s) => s.id === "jpml");
  const tracedSource = sources.find((s) => s.id === traced);
  const lit = (lane: Lane) =>
    !traced || lane.source === traced || (lane.output !== undefined && !!tracedSource?.feeds.includes(lane.output));
  const outputLit = (name: string) => !traced || !!tracedSource?.feeds.includes(name);

  // The box: the big line says when the pipeline ran, the small line what it found.
  const failed = !running && (state.status === "error" || (state.status === "idle" && lastRun?.status === "error"));
  const freshColor = RING[jpml?.status ?? "stale"];
  const reportDate = fmtDate(jpml?.as_of);
  let label: string;
  let labelColor: string;
  let small: string;
  if (running) {
    label = "Pulling new data…";
    labelColor = "#ffc15e";
    small = `Step ${Math.min(state.step + 1, 4)} of 4 · ${STEP_NAMES[Math.min(state.step, 3)]}`;
  } else if (failed) {
    label = `Sync failed, ${checkedAt(lastRun?.finished_at ?? null)}`;
    labelColor = "#ff6b5a";
    small = `Still using ${reportDate} report`;
  } else if (!state.checked_at) {
    label = "Not synced yet";
    labelColor = freshColor;
    small = `Using ${reportDate} report`;
  } else {
    label = `Synced ${checkedAt(state.checked_at)}`;
    labelColor = freshColor;
    small = notice
      ? `● ${plural(notice.new_reports.length, "new report")} · ${fmtDate(notice.new_reports[notice.new_reports.length - 1])}`
      : lastRun && lastRun.new_reports.length === 0
        ? `Nothing new · ${reportDate} report`
        : `Using ${reportDate} report`;
  }
  const boxStroke = failed ? "#ff6b5a" : notice && !running ? "#2effb4" : "#2bb8ff";
  // Full after a good sync, empty after a failure or before the first one, real progress while running.
  const progress = running ? state.progress : failed || !state.checked_at ? 0 : 1;
  const footer = running
    ? `${state.message} · ${Math.round(state.progress * 100)}%`
    : failed
      ? lastRun?.message ?? state.message
      : `Last checked ${checkedAt(state.checked_at)} · next JPML report expected ${nextReport(jpml?.as_of)} · checks itself on open after ${AUTO_CHECK_HOURS} h`;
  const held = notice ? notice.changes.filter((c) => holdings[c.mdl] !== undefined) : [];

  return (
    <>
    <section className="pl" aria-label="Data pipeline">
      <div className="pl-head">
        <div className="pl-title">
          <span className={`pl-dot ${running ? "busy" : failed ? "bad" : ""}`} />
          DATA PIPELINE <span className="pl-mono">{sources.length} sources → {OUTPUTS.length} views</span>
        </div>
        <span className="pl-mono">hover a source to trace it</span>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Data sources flowing into the dashboard views">
        <defs>
          <filter id="pl-soft" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="4" />
          </filter>
          <filter id="pl-tube" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="1.6" />
          </filter>
          <filter id="pl-glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="3" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
          <linearGradient id="pl-bar" x1="0" x2="1" y1="0" y2="0">
            <stop offset="0%" stopColor="#b388ff" />
            <stop offset="55%" stopColor="#2bb8ff" />
            <stop offset="100%" stopColor="#2effb4" />
          </linearGradient>
        </defs>

        {lanes.map((lane, i) => {
          const on = lit(lane);
          const boosted = running && (lane.source === "jpml" || lane.output);
          return (
            <g key={i} opacity={on ? 1 : 0.12}>
              <path d={lane.d} fill="none" stroke={lane.color} strokeWidth={3} filter="url(#pl-tube)"
                opacity={traced && on ? 0.4 : boosted ? 0.45 : 0.14} />
              <path d={lane.d} fill="none" stroke={lane.color} strokeWidth={0.8}
                opacity={traced && on ? 0.8 : boosted ? 0.85 : 0.35} />
              <path className="pl-beam" d={lane.d} fill="none" stroke={lane.color} strokeWidth={7}
                strokeLinecap="round" opacity={0.55} filter="url(#pl-soft)" strokeDasharray="0 1000" />
              <path className="pl-beam" d={lane.d} fill="none" stroke={lane.color} strokeWidth={2.6}
                strokeLinecap="round" opacity={0.9} strokeDasharray="0 1000" />
              <path className="pl-beam" ref={(el) => { beams.current[i] = el; }} d={lane.d} fill="none"
                stroke="#ffffff" strokeWidth={1.6} strokeLinecap="round" opacity={0.95} strokeDasharray="0 1000" />
            </g>
          );
        })}

        {sources.map((s: PipelineSource, i) => {
          const y = SOURCE_Y[i];
          const circumference = 2 * Math.PI * 9;
          return (
            <g key={s.id} className="pl-source" onMouseEnter={() => setTraced(s.id)} onMouseLeave={() => setTraced(null)}>
              <title>{`${s.name}: ${s.count}${s.as_of ? `, as of ${fmtDate(s.as_of)}` : ""} (${s.status})`}</title>
              <rect x={14} y={y - 20} width={162} height={40} rx={9} fill="#0d1428" stroke="#202a4a" />
              <circle cx={34} cy={y} r={9} fill="none" stroke="#1f2947" strokeWidth={3} />
              <circle cx={34} cy={y} r={9} fill="none" stroke={RING[s.status]} strokeWidth={3} strokeLinecap="round"
                strokeDasharray={`${circumference * s.freshness} ${circumference}`} transform={`rotate(-90 34 ${y})`}
                filter="url(#pl-glow)" />
              <circle cx={34} cy={y} r={3} fill={COLOR[s.id]} filter="url(#pl-glow)" />
              <text x={50} y={y - 3} className="pl-text">{s.name}</text>
              <text x={50} y={y + 12} className="pl-sub">{s.detail ? `${s.count} · ${s.detail}` : s.count}</text>
            </g>
          );
        })}

        <rect x={PX} y={PY} width={PW} height={PH} rx={14} fill="#0c1630" stroke={boxStroke} strokeWidth={1.4}
          filter="url(#pl-glow)" />
        <text x={PX + PW / 2} y={PY + 19} textAnchor="middle" className="pl-text" fill={labelColor}
          style={{ fill: labelColor }}>
          {label}
        </text>
        <rect x={PX + 16} y={PY + 28} width={PW - 32} height={8} rx={4} fill="#132244" stroke="#24345e" />
        <text x={PX + PW / 2} y={PY + 52} textAnchor="middle" className={`pl-sub${notice && !running ? " pl-new" : ""}`}>
          {small}
        </text>
        <g className="pl-fill" style={{ transform: `scaleX(${progress})` }}>
          <rect x={PX + 16} y={PY + 28} width={PW - 32} height={8} rx={4} fill="url(#pl-bar)" opacity={0.6}
            filter="url(#pl-soft)" />
          <rect x={PX + 16} y={PY + 28} width={PW - 32} height={8} rx={4} fill="url(#pl-bar)" />
          <rect x={PX + 18} y={PY + 29} width={PW - 36} height={2} rx={1} fill="#ffffff" opacity={0.7} />
        </g>

        {OUTPUTS.map((o) => (
          <g key={o.name} opacity={outputLit(o.name) ? 1 : 0.3}>
            <rect x={OUT_X} y={o.y - 17} width={160} height={34} rx={17} fill="#0c1630" stroke="#2bb8ff"
              strokeOpacity={0.4} />
            <circle cx={OUT_X + 16} cy={o.y} r={3.5} fill="#7dd3fc" filter="url(#pl-glow)" />
            <text x={OUT_X + 28} y={o.y + 4} className="pl-text">{o.name}</text>
          </g>
        ))}
      </svg>

      <div className="pl-foot">
        <span className="pl-mono">{footer}</span>
        <button className="pl-btn" onClick={refresh} disabled={running}>
          <span className={running ? "pl-spin" : ""}>↻</span> {running ? "Refreshing" : "Refresh"}
        </button>
      </div>
    </section>

    {notice && !running && (
      <div className="pl-note" role="status">
        <span className="pl-note-dot" />
        <div className="pl-note-body">
          <div>
            <b>
              New JPML report{notice.new_reports.length > 1 ? "s" : ""}:{" "}
              {notice.new_reports.map(fmtDate).join(", ")}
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
                  <>now tracked: <span className={`trk-pill ${c.label_to.toLowerCase().replace(/ /g, "-")}`}>{c.label_to}</span></>
                ) : c.label_from !== c.label_to ? (
                  <>
                    <span className={`trk-pill ${c.label_from.toLowerCase().replace(/ /g, "-")}`}>{c.label_from}</span> →{" "}
                    <span className={`trk-pill ${c.label_to.toLowerCase().replace(/ /g, "-")}`}>{c.label_to}</span>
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
        <button className="pl-note-x" onClick={dismiss}>
          Dismiss
        </button>
      </div>
    )}
    </>
  );
}
