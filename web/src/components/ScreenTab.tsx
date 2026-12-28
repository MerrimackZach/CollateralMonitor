import { useState } from "react";
import { screenCase } from "../api";
import { SYMBOL } from "../covenantWords";
import { formatMoney, formatPercent, formatRatio, label } from "../format";
import type { LoanFigures, ScreenReport, ScreenRequest, ShareChange } from "../types";
import { StatCard } from "./StatCard";

// The What if sub-tab (docs/screening.md): enter a case the firm might fund and see what it would do
// to the loan. POST /firms/{id}/screen does every calculation and saves nothing; this collects the
// inputs and lays out the answer.

const CASE_TYPES = ["pi", "class_action", "mass_tort"] as const;
const STAGES = ["filed", "discovery", "settlement_talks"] as const;

function oneYearAgo(): string {
  const d = new Date();
  d.setFullYear(d.getFullYear() - 1);
  return d.toISOString().slice(0, 10);
}

const START: ScreenRequest = {
  case_type: "pi",
  stage: "settlement_talks",
  filed_date: oneYearAgo(),
  projected_fee: "150000",
  jurisdiction: "NY",
  mdl_docket: null,
  fee_share: "1",
  advance: "0",
};

// Display only: the change between two exact decimal strings, with a sign.
function signedMoney(after: string, before: string): string {
  const n = Number(after) - Number(before);
  if (Math.abs(n) < 0.5) return "–";
  return `${n > 0 ? "+" : "−"}${formatMoney(String(Math.abs(n)))}`;
}

function signedPoints(after: number, before: number): string {
  const n = (after - before) * 100;
  if (Math.abs(n) < 0.05) return "–";
  return `${n > 0 ? "+" : "−"}${Math.abs(n).toFixed(1)} pts`;
}

function money(v: string | null): string {
  return v === null ? "n/a" : formatMoney(v);
}

function chance(v: number | null): string {
  return v === null ? "n/a" : formatPercent(v);
}

function Level({ f }: { f: LoanFigures }) {
  return (
    <span className={`lr-level ${f.covenant_level}`}>
      {SYMBOL[f.covenant_level]} {f.covenant_level}
    </span>
  );
}

function BeforeAfter({ r }: { r: ScreenReport }) {
  const { before: b, after: a } = r;
  const rows: [string, string, string, string][] = [
    ["Present value", formatMoney(b.present_value), formatMoney(a.present_value), signedMoney(a.present_value, b.present_value)],
    ["Counted value (after caps)", formatMoney(b.counted_value), formatMoney(a.counted_value), signedMoney(a.counted_value, b.counted_value)],
    ["Borrowing base", formatMoney(b.borrowing_base), formatMoney(a.borrowing_base), signedMoney(a.borrowing_base, b.borrowing_base)],
    ["Loan balance", formatMoney(b.outstanding), formatMoney(a.outstanding), signedMoney(a.outstanding, b.outstanding)],
    ["Available credit", formatMoney(b.available_credit), formatMoney(a.available_credit), signedMoney(a.available_credit, b.available_credit)],
    ["Loan over base", formatMoney(b.shortfall), formatMoney(a.shortfall), signedMoney(a.shortfall, b.shortfall)],
    ["Coverage", formatRatio(b.coverage_ratio), formatRatio(a.coverage_ratio), ""],
    ["Cushion above the covenant line", money(b.cushion), money(a.cushion),
      b.cushion !== null && a.cushion !== null ? signedMoney(a.cushion, b.cushion) : ""],
    ["Simulated breach chance", chance(b.breach_probability), chance(a.breach_probability),
      b.breach_probability !== null && a.breach_probability !== null
        ? signedPoints(a.breach_probability, b.breach_probability) : ""],
    ["Breach chance with assumption ranges", chance(b.breach_probability_ranges), chance(a.breach_probability_ranges),
      b.breach_probability_ranges !== null && a.breach_probability_ranges !== null
        ? signedPoints(a.breach_probability_ranges, b.breach_probability_ranges) : ""],
  ];
  return (
    <div className="table-scroll">
      <table className="table screen-table">
        <thead>
          <tr>
            <th>The loan</th>
            <th className="num">Today</th>
            <th className="num">With this case</th>
            <th className="num">Change</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, before, after, change]) => (
            <tr key={name}>
              <td>{name}</td>
              <td className="num">{before}</td>
              <td className="num">{after}</td>
              <td className="num">{change}</td>
            </tr>
          ))}
          <tr>
            <td>Covenant status</td>
            <td className="num"><Level f={b} /></td>
            <td className="num"><Level f={a} /></td>
            <td />
          </tr>
        </tbody>
      </table>
    </div>
  );
}

function shareName(s: ShareChange): string {
  if (s.key === "single_case") return "This case alone";
  if (s.key === "case_type") return `${label(s.label)} cases`;
  if (s.key === "jurisdiction") return `Cases in ${s.label}`;
  return `MDL ${s.label}`;
}

function Shares({ shares }: { shares: ShareChange[] }) {
  return (
    <table className="table screen-table">
      <thead>
        <tr>
          <th>Share of the portfolio</th>
          <th className="num">Today</th>
          <th className="num">With this case</th>
          <th className="num">Cap</th>
          <th>Against the cap</th>
        </tr>
      </thead>
      <tbody>
        {shares.map((s) => (
          <tr key={s.key}>
            <td>{shareName(s)}</td>
            <td className="num">{s.key === "single_case" ? "–" : formatPercent(s.before)}</td>
            <td className="num">{formatPercent(s.after)}</td>
            <td className="num">{s.limit === null ? "none" : formatPercent(s.limit)}</td>
            <td className={s.over_after ? "lr-level breach" : "lr-level ok"}>
              {s.over_after ? (s.over_before ? "already over" : "pushed over") : "within"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Result({ r }: { r: ScreenReport }) {
  const c = r.case;
  return (
    <>
      {r.flags.length > 0 && (
        <ul className="screen-flags" aria-label="What to look at">
          {r.flags.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      )}

      <h4>The case on its own</h4>
      <div className="cards">
        <StatCard label="Present value" value={formatMoney(c.present_value)}
          note={`expected fee ${formatMoney(c.expected_fee)}, discounted`} />
        <StatCard label="Value range" value={`$0 or ${formatMoney(c.value_if_recovers)}`}
          note="if it loses, or if it recovers" />
        <StatCard label="Recovery chance" value={formatPercent(Number(c.win_probability))}
          note={`about ${Number(c.years_remaining)} years to resolve`} />
        <StatCard label="Net fee" value={formatMoney(c.net_fee)}
          note={c.eligible ? "what the firm keeps if it recovers" : "this case type has no advance rate"} />
      </div>

      <h4>What it does to the loan</h4>
      <p className="muted">
        It adds {formatMoney(r.added_counted_value)} of counted value and {formatMoney(r.added_borrowing_base)} of
        borrowing base{Number(r.advance) > 0 ? `, with ${formatMoney(r.advance)} lent against it` : ""}. The breach
        chance uses the same {r.n_scenarios.toLocaleString()} simulated futures for the cases already held, so the
        change comes from this case alone.
      </p>
      <BeforeAfter r={r} />

      <h4>Concentration</h4>
      <Shares shares={r.shares} />
      <p className="muted">
        Shares of total present value. Caps are shares of the total, so a new case can also loosen the caps on cases
        already held. Assumptions version {r.version}. {r.note}
      </p>
    </>
  );
}

export function ScreenTab({ firmId }: { firmId: number }) {
  const [form, setForm] = useState<ScreenRequest>(START);
  const [sharePct, setSharePct] = useState("100");
  const [result, setResult] = useState<ScreenReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const update = (changes: Partial<ScreenRequest>) => setForm((f) => ({ ...f, ...changes }));

  const submit = () => {
    setBusy(true);
    setError(null);
    const body: ScreenRequest = {
      ...form,
      jurisdiction: form.jurisdiction.trim().toUpperCase(),
      mdl_docket: form.case_type === "mass_tort" && form.mdl_docket ? form.mdl_docket.trim() : null,
      fee_share: (Number(sharePct) / 100).toFixed(4),
      advance: form.advance === "" ? "0" : form.advance,
    };
    screenCase(firmId, body)
      .then(setResult)
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  };

  return (
    <section>
      <h3>What if we fund this case?</h3>
      <p className="muted">
        Enter a case the firm might take on. The loan is worked out without it and with it, by the same rules as
        this page, and nothing is saved. Decision support, not a prediction, and not legal advice.
      </p>
      <form
        className="cmp-form"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <label>
          Case type
          <select
            value={form.case_type}
            onChange={(e) => update({ case_type: e.target.value as ScreenRequest["case_type"] })}
          >
            {CASE_TYPES.map((t) => (
              <option key={t} value={t}>
                {label(t)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Stage
          <select value={form.stage} onChange={(e) => update({ stage: e.target.value as ScreenRequest["stage"] })}>
            {STAGES.map((s) => (
              <option key={s} value={s}>
                {label(s)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Filed
          <input type="date" value={form.filed_date} onChange={(e) => update({ filed_date: e.target.value })} />
        </label>
        <label>
          State
          <input
            type="text"
            maxLength={2}
            value={form.jurisdiction}
            onChange={(e) => update({ jurisdiction: e.target.value.toUpperCase() })}
          />
        </label>
        <label>
          Projected fee ($)
          <input
            type="number"
            min="1"
            step="any"
            value={form.projected_fee}
            onChange={(e) => update({ projected_fee: e.target.value })}
          />
        </label>
        <label>
          Firm's share of the fee (%)
          <input type="number" min="1" max="100" step="any" value={sharePct} onChange={(e) => setSharePct(e.target.value)} />
        </label>
        {form.case_type === "mass_tort" && (
          <label>
            MDL docket (optional)
            <input
              type="text"
              inputMode="numeric"
              placeholder="like 2738"
              value={form.mdl_docket ?? ""}
              onChange={(e) => update({ mdl_docket: e.target.value || null })}
            />
          </label>
        )}
        <label>
          Lend against it ($)
          <input
            type="number"
            min="0"
            step="any"
            value={form.advance}
            onChange={(e) => update({ advance: e.target.value })}
          />
        </label>
        <button type="submit" className="cmp-submit" disabled={busy}>
          {busy ? "Screening…" : "Screen this case"}
        </button>
      </form>
      {error && <p className="error">Could not screen the case: {error}</p>}
      {result && <Result r={result} />}
    </section>
  );
}
