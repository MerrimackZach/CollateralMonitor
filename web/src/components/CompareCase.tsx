import { useEffect, useRef, useState } from "react";
import { comparePublic, getPublicOptions } from "../api";
import { formatMoney, formatPercent, label } from "../format";
import type { CaseSeed, CompareRequest, CompareResult, PublicOptions } from "../types";
import { ShareOpenChart } from "./PublicCharts";
import { StatCard } from "./StatCard";

const CASE_TYPES = ["pi", "class_action", "mass_tort"] as const;
const STAGES = ["filed", "discovery", "settlement_talks"] as const;
const LIST_LIMIT = 40; // choices shown per list, most cases first

function twoYearsAgo(): string {
  const d = new Date();
  d.setFullYear(d.getFullYear() - 2);
  return d.toISOString().slice(0, 10);
}

// The portfolio's states, so a sent case can list that state's federal courts first.
const STATE_NAMES: Record<string, string> = {
  NY: "New York",
  CA: "California",
  TX: "Texas",
  FL: "Florida",
  IL: "Illinois",
  NJ: "New Jersey",
  PA: "Pennsylvania",
  OH: "Ohio",
};

function isOneOf<T extends string>(list: readonly T[], value: string): value is T {
  return (list as readonly string[]).includes(value);
}

// The form's starting values: blank, or filled from a case sent by the Compare button.
function startForm(seed?: CaseSeed): CompareRequest {
  return {
    case_type: seed && isOneOf(CASE_TYPES, seed.case_type) ? seed.case_type : "pi",
    filed_date: seed?.filed_date ?? twoYearsAgo(),
    stage: seed && isOneOf(STAGES, seed.stage) ? seed.stage : "filed",
    projected_fee: seed ? String(Math.round(Number(seed.projected_fee))) : "100000",
    nos: null,
    district: null,
    mdl_docket: seed?.case_type === "mass_tort" ? seed.mdl_docket : null,
    include_paper_closures: true,
  };
}

// A figure, or "few cases" beside it when it rests on fewer than 30 comparables.
function figure(value: number | null, fewCases: boolean, format: (v: number) => string): string {
  if (value === null) return "beyond the data";
  return fewCases ? `${format(value)} (few cases)` : format(value);
}

// "Compare a case": enter what is known about a case and see how comparable
// federal cases went, next to the model's view. POST /public/compare does
// every calculation; this only collects the inputs and draws the answer.
// With a seed (a case sent from a firm's page) it fills itself in and runs at once.
export function CompareCase({ seed }: { seed?: CaseSeed }) {
  const [options, setOptions] = useState<PublicOptions | null>(null);
  const [form, setForm] = useState<CompareRequest>(() => startForm(seed));
  const [result, setResult] = useState<CompareResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(seed !== undefined); // a sent case is compared straight away
  const top = useRef<HTMLElement>(null);

  // A sent case: scroll the form into view and run the comparison once.
  useEffect(() => {
    if (!seed) return;
    top.current?.scrollIntoView({ behavior: "smooth" });
    let cancelled = false;
    comparePublic(startForm(seed))
      .then((r) => {
        if (!cancelled) setResult(r);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [seed]);

  useEffect(() => {
    let cancelled = false;
    getPublicOptions()
      .then((o) => {
        if (!cancelled) setOptions(o);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const update = (changes: Partial<CompareRequest>) => setForm((f) => ({ ...f, ...changes }));

  const submit = () => {
    setBusy(true);
    setError(null);
    comparePublic(form)
      .then(setResult)
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  };

  const nosChoices = options?.nos[form.case_type]?.slice(0, LIST_LIMIT) ?? [];
  // The sent case's MDL stays selectable even if it isn't among the largest.
  const topMdls = (options?.mdls ?? []).slice(0, LIST_LIMIT);
  const mdlChoices =
    form.mdl_docket && !topMdls.some((c) => c.value === form.mdl_docket)
      ? [...topMdls, ...(options?.mdls ?? []).filter((c) => c.value === form.mdl_docket)]
      : topMdls;

  // A sent case's state goes first in the court list, so its federal courts are easy to find.
  const state = seed ? STATE_NAMES[seed.jurisdiction] : undefined;
  const inState = (label: string) => state !== undefined && label.endsWith(` ${state}`);
  const allCourts = options?.courts[form.case_type] ?? [];
  const courtChoices = [
    ...allCourts.filter((c) => inState(c.label)),
    ...allCourts.filter((c) => !inState(c.label)).slice(0, LIST_LIMIT),
  ];

  return (
    <section ref={top}>
      <h3>Compare a case with public cases</h3>
      {seed && (
        <p className="cmp-seed">
          Filled in from {seed.source}: {label(seed.case_type)}, {label(seed.stage)}, filed {seed.filed_date} in{" "}
          {state ?? seed.jurisdiction}, fee {formatMoney(seed.projected_fee)}
          {seed.mdl_docket ? `, in MDL ${seed.mdl_docket}` : ""}.{" "}
          {seed.mdl_docket
            ? "The comparison starts from public cases in the same MDL."
            : "Portfolio cases don't record a nature of suit or court, so this first match is broad. Pick them below to narrow it"}
          {!seed.mdl_docket && state ? ` (${state}'s federal courts are listed first)` : ""}
          {!seed.mdl_docket ? ", then press Compare." : ""}
        </p>
      )}
      <p className="muted">
        Enter what you know about a case. The comparison finds the most similar federal cases (same MDL, else the
        same nature of suit and court, widening until at least 200 were still open at this case's age) and shows
        how those cases went from here on.
      </p>
      <div className="cmp-form">
        <label>
          Case type
          <select
            value={form.case_type}
            onChange={(e) =>
              update({
                case_type: e.target.value as CompareRequest["case_type"],
                nos: null,
                district: null,
                mdl_docket: null,
              })
            }
          >
            {CASE_TYPES.map((t) => (
              <option key={t} value={t}>
                {label(t)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Filed
          <input type="date" value={form.filed_date} onChange={(e) => update({ filed_date: e.target.value })} />
        </label>
        <label>
          Stage (for the model)
          <select value={form.stage} onChange={(e) => update({ stage: e.target.value as CompareRequest["stage"] })}>
            {STAGES.map((s) => (
              <option key={s} value={s}>
                {label(s)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Projected fee ($)
          <input
            type="number"
            min="1"
            step="1000"
            value={form.projected_fee}
            onChange={(e) => update({ projected_fee: e.target.value })}
          />
        </label>
        <label>
          Nature of suit
          <select
            value={form.nos ?? ""}
            onChange={(e) => update({ nos: e.target.value === "" ? null : Number(e.target.value) })}
          >
            <option value="">Any</option>
            {nosChoices.map((c) => (
              <option key={c.value} value={c.value}>
                {`${c.label} (${c.cases.toLocaleString()})`}
              </option>
            ))}
          </select>
        </label>
        <label>
          Court
          <select
            value={form.district ?? ""}
            onChange={(e) => update({ district: e.target.value === "" ? null : e.target.value })}
          >
            <option value="">Any</option>
            {courtChoices.map((c) => (
              <option key={c.value} value={c.value}>
                {`${c.label} (${c.cases.toLocaleString()})`}
              </option>
            ))}
          </select>
        </label>
        {form.case_type === "mass_tort" && (
          <label>
            MDL
            <select
              value={form.mdl_docket ?? ""}
              onChange={(e) => update({ mdl_docket: e.target.value === "" ? null : e.target.value })}
            >
              <option value="">None or unknown</option>
              {mdlChoices.map((c) => (
                <option key={c.value} value={c.value}>
                  {`${c.label} (${c.cases.toLocaleString()})`}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="cmp-check">
          <input
            type="checkbox"
            checked={form.include_paper_closures}
            onChange={(e) => update({ include_paper_closures: e.target.checked })}
          />
          Count paper closures as ended
        </label>
        <button className="toggle-btn active cmp-submit" onClick={submit} disabled={busy}>
          {busy ? "Comparing…" : "Compare"}
        </button>
      </div>

      {error && <p className="error">Could not compare: {error}</p>}

      {result && (
        <div className="cmp-result">
          <p className={result.match_level === "case_type" ? "alert-banner watch" : "muted"}>
            Compared with {result.match_description}: {result.comparable_cases.toLocaleString()} cases, of which{" "}
            {result.at_risk.toLocaleString()} were still open at this case's age ({result.age_months.toFixed(1)}{" "}
            months).
            {result.match_level === "case_type" &&
              " Too few closer matches, so this uses every case of this type: read it as a broad guide."}
          </p>
          <div className="cards">
            <StatCard
              label="Median time left"
              value={result.median_months_left === null ? "not reached" : `${result.median_months_left} months`}
              note={
                result.median_months_left === null
                  ? `fewer than half ended in the ${result.follow_up_months} months the data covers`
                  : "half of comparable cases had ended by then"
              }
            />
            {(["12", "24", "36"] as const).map((h) => (
              <StatCard
                key={h}
                label={`Ends within ${Number(h) / 12} year${h === "12" ? "" : "s"}`}
                value={figure(result.end_within[h].value, result.end_within[h].few_cases, formatPercent)}
              />
            ))}
            <StatCard
              label="Recovery"
              value={figure(result.recovery.value, result.recovery.few_cases, formatPercent)}
              note={`among ${result.recovery.cases.toLocaleString()} comparable cases that ended after this age`}
            />
            <StatCard
              label="Older than"
              value={result.age_percentile === null ? "n/a" : formatPercent(result.age_percentile)}
              note="of comparable cases still open"
            />
          </div>

          <ShareOpenChart
            title="Share still open from today: comparable cases vs the model"
            xLabel="months from today"
            series={[
              {
                label: "Comparable cases",
                months: result.curve_months,
                values: result.comparables_curve,
                kind: "public",
              },
              { label: "Model", months: result.curve_months, values: result.model_curve, kind: "model" },
            ]}
          />

          <table className="table">
            <thead>
              <tr>
                <th>Value of this case</th>
                <th className="num">Chance of recovery</th>
                <th className="num">Years to resolution</th>
                <th className="num">Present value</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Model ({label(form.stage)})</td>
                <td className="num">{formatPercent(result.model.probability)}</td>
                <td className="num">{result.model.years.toFixed(2)}</td>
                <td className="num">{formatMoney(result.model.present_value)}</td>
              </tr>
              <tr>
                <td>Comparable cases</td>
                {result.comparables === null ? (
                  <td className="num" colSpan={3}>
                    no comparable case has ended after this age yet
                  </td>
                ) : (
                  <>
                    <td className="num">
                      {formatPercent(result.comparables.probability)}
                      {result.recovery.few_cases && " (few cases)"}
                    </td>
                    <td className="num">
                      {result.comparables.at_least_years && "at least "}
                      {result.comparables.years.toFixed(2)}
                    </td>
                    <td className="num">
                      {result.comparables.at_least_years && "at most "}
                      {formatMoney(result.comparables.present_value)}
                    </td>
                  </>
                )}
              </tr>
            </tbody>
          </table>
          <p className="muted">
            Same fee and 12% discount rate on both rows; only the chance and the timing differ. Federal cases only,
            no settlement amounts, and a funder's cases are selected, not average: this is decision support, not a
            prediction.
          </p>
        </div>
      )}
    </section>
  );
}
