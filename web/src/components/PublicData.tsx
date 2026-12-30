import { useEffect, useState } from "react";
import { getPublicData, publicReportPath } from "../api";
import { DownloadButton } from "./DownloadButton";
import { formatPercent, label } from "../format";
import type { CaseSeed, PublicComparison, PublicData as PublicDataT } from "../types";
import { CompareCase } from "./CompareCase";
import { Dumbbell, MdlMap, ShareOpenChart } from "./PublicCharts";
import type { DumbbellRow } from "./PublicCharts";
import { StatCard } from "./StatCard";
import { SubTabs } from "./SubTabs";

const CASE_TYPES = ["pi", "class_action", "mass_tort"];

type PublicView = "compare" | "findings" | "model" | "timing";
const PUBLIC_VIEWS: { id: PublicView; label: string }[] = [
  { id: "compare", label: "Compare a case" },
  { id: "findings", label: "Findings" },
  { id: "model", label: "Model vs court data" },
  { id: "timing", label: "How long cases take" },
];

function rows(comparisons: PublicComparison[], measure: PublicComparison["measure"]): DumbbellRow[] {
  return CASE_TYPES.map((t) => {
    const c = comparisons.find((x) => x.case_type === t && x.measure === measure);
    return { label: label(t), model: c?.model ?? 0, public: c?.public ?? null };
  });
}

const months = (v: number) => v.toFixed(1);
const share = (v: number) => `${Math.round(v * 100)}%`;
const points = (model: number, pub: number, more: string, less: string) => {
  const diff = (model - pub) * 100;
  return Math.abs(diff) < 0.05 ? "the same" : `model ${Math.abs(diff).toFixed(1)} pts ${diff > 0 ? more : less}`;
};

// The "Public data" page: what federal court data says about the model's
// assumptions (Track B). Everything shown comes from GET /public-data. One sub-tab at a time;
// the page opens on Compare, including when a portfolio case is sent here.
export function PublicData({ seed }: { seed: { case: CaseSeed; key: number } | null }) {
  const [data, setData] = useState<PublicDataT | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [caseType, setCaseType] = useState("pi");
  const [selected, setSelected] = useState<string | null>(null);
  const [view, setView] = useState<PublicView>("compare");

  useEffect(() => {
    let cancelled = false;
    getPublicData()
      .then((d) => {
        if (!cancelled) setData(d);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) return <p className="error">Could not load public data: {error}</p>;
  if (data === null) return <p>Loading…</p>;

  const curve = data.curves.find((c) => c.case_type === caseType);
  const massTort = data.curves.find((c) => c.case_type === "mass_tort");
  const modelOpen3 = data.comparisons.find((c) => c.case_type === "mass_tort" && c.measure === "open_3y");
  const modelRecovery = data.comparisons.find((c) => c.case_type === "mass_tort" && c.measure === "recovery");
  const mdl = data.mdls.find((m) => m.mdl === selected) ?? data.mdls[0];
  const typical = data.typical_mdl;

  return (
    <>
      <h2>Public court data</h2>
      <p className="subtitle">
        The model's assumptions against every federal civil case filed October 2021 to September 2026 (FJC
        Integrated Database) and the JPML's MDL reports.
        <DownloadButton path={publicReportPath} filename="public-data-validation.pdf" label="Export PDF report" />
      </p>

      <SubTabs label="Public data views" tabs={PUBLIC_VIEWS} value={view} onChange={setView} />

      {view === "compare" && <CompareCase key={seed?.key ?? 0} seed={seed?.case} />}

      {view === "findings" && (
        <section>
          <h3>The answer in four questions</h3>
          <div className="pd-cards">
            {data.cards.map((c) => (
              <div className="pd-card" key={c.question}>
                <div className="pd-card-q">{c.question}</div>
                <p>{c.answer}</p>
                <p className="muted">
                  <span className={`pd-conf ${c.confidence.toLowerCase()}`}>{c.confidence}</span> {c.why_confident}
                </p>
                <p>
                  <strong>For a lender:</strong> {c.meaning}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      {view === "model" && (
        <section>
          <h3>Model vs court data</h3>
          <p className="muted">
            "Model" here is version 1, the original assumptions: this page is the analysis that led to the
            recalibration. The figures elsewhere use the version in force (see the Assumptions tab).
          </p>
          <div className="legend">
            <span className="legend-item">
              <span className="swatch pd-swatch-model" /> Model
            </span>
            <span className="legend-item">
              <span className="swatch pd-swatch-public" /> Court data
            </span>
          </div>
          <Dumbbell
            title="Median months from filing to resolution"
            rows={rows(data.comparisons, "median_months")}
            max={60}
            ticks={[0, 12, 24, 36, 48, 60]}
            format={months}
            gap={(m, p) => `model ${Math.abs(m - p).toFixed(1)} months ${m > p ? "slower" : "faster"}`}
          />
          <Dumbbell
            title="Share of cases still open 3 years after filing"
            rows={rows(data.comparisons, "open_3y")}
            max={1}
            ticks={[0, 0.25, 0.5, 0.75, 1]}
            format={share}
            gap={(m, p) => `${points(m, p, "more", "fewer")} still open`}
          />
          <Dumbbell
            title="Chance of recovery for a case at filing"
            rows={rows(data.comparisons, "recovery")}
            max={1}
            ticks={[0, 0.25, 0.5, 0.75, 1]}
            format={share}
            gap={(m, p) => points(m, p, "higher", "lower")}
          />
        </section>
      )}

      {view === "timing" && (
        <section>
          <h3>How long cases stay open</h3>
          <div className="toggle">
            {CASE_TYPES.map((t) => (
              <button
                key={t}
                className={`toggle-btn${t === caseType ? " active" : ""}`}
                onClick={() => setCaseType(t)}
              >
                {label(t)}
              </button>
            ))}
          </div>
          {curve && (
            <ShareOpenChart
              title={`${label(caseType)}: share of cases still open`}
              series={[
                { label: "Court data", months: curve.months, values: curve.public, kind: "public" },
                { label: "Model", months: curve.months, values: curve.model, kind: "model" },
              ]}
              band={{ months: curve.months, low: curve.public_low, high: curve.public_high }}
            />
          )}
          <p className="muted">
            Solid: court data, with its 95% band. Dashed: the model. The model expects almost every case to end in a
            narrow window; real cases end steadily over years, with a long tail still open at five years.
          </p>
        </section>
      )}

      {view === "timing" && data.mdls.length > 0 && massTort && modelOpen3 && modelRecovery && (
          <section>
            <h3>Mass torts, MDL by MDL</h3>
            <div className="cards">
              <StatCard
                label="Typical MDL: median months"
                value={typical.median_months === null ? "not reached" : typical.median_months.toFixed(1)}
                note="each MDL counted once"
              />
              <StatCard
                label="Typical MDL: open at 3 years"
                value={typical.open_at_36_months === null ? "n/a" : formatPercent(typical.open_at_36_months)}
                note={`model ${formatPercent(modelOpen3.model)}`}
              />
              <StatCard
                label="Typical MDL: recovery so far"
                value={typical.narrow_recovery === null ? "n/a" : formatPercent(typical.narrow_recovery)}
                note={`model ${formatPercent(modelRecovery.model)}`}
              />
            </div>
            <MdlMap
              points={data.mdls
                .filter((m) => m.narrow_recovery !== null)
                .map((m) => ({
                  id: m.mdl,
                  name: m.short_name,
                  open3: m.open_at_36_months,
                  recovery: m.narrow_recovery ?? 0,
                  cases: m.cases,
                  paper: (m.paper_closures ?? 0) > 0.5,
                }))}
              model={{ open3: modelOpen3.model, recovery: modelRecovery.model }}
              selected={mdl?.mdl ?? null}
              onSelect={setSelected}
            />
            <p className="muted">
              Each bubble is an MDL with at least 500 cases, sized by cases. Grey bubbles are mostly paper closures.
              Click a bubble or a row to see that MDL's curve.
            </p>
            {mdl && (
              <ShareOpenChart
                title={`${mdl.short_name} (MDL ${mdl.mdl}): share of cases still open`}
                series={[
                  {
                    label: mdl.short_name,
                    months: mdl.share_open.map((_, i) => i),
                    values: mdl.share_open,
                    kind: "public",
                  },
                  { label: "Model, mass torts", months: massTort.months, values: massTort.model, kind: "model" },
                ]}
              />
            )}
            <table className="table">
              <thead>
                <tr>
                  <th>MDL</th>
                  <th className="num">Cases</th>
                  <th className="num">Median months</th>
                  <th className="num">Open at 3 years</th>
                  <th className="num">Recovery so far</th>
                  <th className="num">JPML resolved</th>
                </tr>
              </thead>
              <tbody>
                {data.mdls.map((m) => (
                  <tr
                    key={m.mdl}
                    className={`pd-row${m.mdl === mdl?.mdl ? " selected" : ""}`}
                    onClick={() => setSelected(m.mdl)}
                  >
                    <td title={m.litigation}>
                      {m.mdl} {m.short_name}
                    </td>
                    <td className="num">{m.cases.toLocaleString()}</td>
                    <td className="num">{m.median_months === null ? "not reached" : m.median_months.toFixed(1)}</td>
                    <td className="num">{formatPercent(m.open_at_36_months)}</td>
                    <td className="num">{m.narrow_recovery === null ? "n/a" : formatPercent(m.narrow_recovery)}</td>
                    <td className="num">
                      {m.jpml_resolved_share === null ? "n/a" : formatPercent(m.jpml_resolved_share)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
      )}

      {view === "findings" && (
        <section>
          <h3>The findings in numbers</h3>
          <ul className="pd-findings">
            {data.findings.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
