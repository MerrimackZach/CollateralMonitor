import { useState } from "react";
import { getLendingRange } from "../api";
import { SYMBOL } from "../covenantWords";
import { formatMoney, formatPercent, formatRatio, label } from "../format";
import type { FirmFigures, Level, RangePosition } from "../types";
import { useFirmData } from "../useFirmData";

// The lending range (recalibration addenda 1 and 2): what the borrowing base would be under the
// safe, middle and aggressive assumptions. Only the middle (the version in force) sets the limit.
// Every number comes from GET /firms/{id}/lending-range; this only draws it.

const LEVEL_WORD: Record<Level, string> = { ok: "ok", watch: "watch", breach: "breach" };

function positionName(p: number): string {
  if (p === 0) return "Safe";
  if (p === 50) return "Middle: the official figure";
  if (p === 100) return "Aggressive";
  return p < 50 ? `${(50 - p) * 2}% of the way from middle to safe` : `${(p - 50) * 2}% of the way from middle to aggressive`;
}

function Column({ title, figures, official }: { title: string; figures: FirmFigures; official?: boolean }) {
  return (
    <div className={`lr-col${official ? " official" : ""}`}>
      <div className="card-label">{title}</div>
      <div className="lr-col-value">{formatMoney(figures.borrowing_base)}</div>
      <div className="card-note">
        coverage {formatRatio(figures.coverage_ratio)}
        {figures.breach_probability !== null && <>, breach chance {formatPercent(figures.breach_probability)}</>}
      </div>
      <div className={`lr-level ${figures.covenant_level}`}>
        {SYMBOL[figures.covenant_level]} {LEVEL_WORD[figures.covenant_level]}
      </div>
    </div>
  );
}

export function LendingRange({ firmId }: { firmId: number }) {
  const { data, error, loading } = useFirmData(getLendingRange, firmId);
  const [position, setPosition] = useState(50); // starts on the official figure

  if (error) return <p className="error">Could not load the lending range: {error}</p>;
  if (loading || data === null) return <p>Loading the lending range…</p>;

  const safe = Number(data.safe.borrowing_base); // display only, for drawing the bar
  const middle = Number(data.middle.borrowing_base);
  const aggressive = Number(data.aggressive.borrowing_base);
  const loan = Number(data.outstanding);
  const at: RangePosition = data.positions.find((p) => p.position === position) ?? data.positions[10];

  // The bar runs a little past the lowest and highest of the four values.
  const low = Math.min(safe, loan) * 0.92;
  const high = Math.max(aggressive, loan) * 1.04;
  const x = (v: number) => `${((v - low) / (high - low)) * 100}%`;
  const short = Number(at.shortfall) > 0;

  return (
    <section>
      <h3>Lending range</h3>
      <p className="muted">
        The borrowing base under the safe, middle and aggressive assumptions (version {data.version} is the middle).
        Only the middle sets the limit; the others show how much depends on it.
      </p>

      {data.watch && (
        <div className="alert-banner watch" role="status">
          <strong>! Watch:</strong> the loan of {formatMoney(data.outstanding)} is above the safe borrowing base of{" "}
          {formatMoney(data.safe.borrowing_base)}, so it depends on the middle assumptions holding.
        </div>
      )}
      {!data.in_order && (
        <p className="muted">
          Here the concentration caps put the three figures out of their usual order, so read each one on its own.
        </p>
      )}

      <div className="lr-bar" role="img" aria-label={`Safe ${formatMoney(data.safe.borrowing_base)}, middle ${formatMoney(data.middle.borrowing_base)}, aggressive ${formatMoney(data.aggressive.borrowing_base)}, loan ${formatMoney(data.outstanding)}`}>
        <div className="lr-band" style={{ left: x(safe), width: `calc(${x(aggressive)} - ${x(safe)})` }} />
        <div className="lr-mark" style={{ left: x(safe) }}><span>Safe</span></div>
        <div className="lr-mark official" style={{ left: x(middle) }}><span>Middle</span></div>
        <div className="lr-mark" style={{ left: x(aggressive) }}><span>Aggressive</span></div>
        <div className={`lr-loan${data.watch ? " above" : ""}`} style={{ left: x(loan) }}><span>Loan</span></div>
        {position !== 50 && <div className="lr-slider-mark" style={{ left: x(Number(at.borrowing_base)) }} />}
      </div>

      <div className="lr-cols">
        <Column title="Safe" figures={data.safe} />
        <Column title="Middle (official)" figures={data.middle} official />
        <Column title="Aggressive" figures={data.aggressive} />
      </div>
      <p className="muted">{data.aggressive_note}</p>

      <div className="lr-slider">
        <label htmlFor="lr-position">Slide between the assumptions</label>
        <div className="lr-slider-row">
          <span className="muted">Safe</span>
          <input
            id="lr-position"
            type="range"
            min={0}
            max={100}
            step={5}
            value={position}
            onChange={(e) => setPosition(Number(e.target.value))}
            aria-valuetext={positionName(position)}
          />
          <span className="muted">Aggressive</span>
        </div>
        <div className="lr-readout" aria-live="polite" aria-atomic="true">
          <strong>{positionName(position)}</strong>
          {position !== 50 && <span className="lr-whatif">what-if only</span>}
          <div>
            Borrowing base {formatMoney(at.borrowing_base)} ·{" "}
            {short ? `loan ${formatMoney(at.shortfall)} over it` : `${formatMoney(at.available_credit)} available`} ·
            coverage {formatRatio(at.coverage_ratio)} · covenants {SYMBOL[at.covenant_level]} {LEVEL_WORD[at.covenant_level]}
          </div>
        </div>
        <p className="muted">
          {data.slider_note} {data.position_status_note}
        </p>
      </div>

      <details className="details">
        <summary>The assumptions behind each case</summary>
        <table className="table">
          <thead>
            <tr>
              <th>Type</th>
              <th>Stage</th>
              <th className="num">Recovery: safe / middle / aggressive</th>
              <th className="num">Ends within 12 months</th>
            </tr>
          </thead>
          <tbody>
            {data.cells.map((c) => (
              <tr key={`${c.case_type}-${c.stage}`}>
                <td>{label(c.case_type)}</td>
                <td>{label(c.stage)}</td>
                <td className="num">{c.recovery.map((r) => formatPercent(Number(r))).join(" / ")}</td>
                <td className="num">{c.ended_12.map((v) => formatPercent(v)).join(" / ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data.cells.some((c) => !c.public_data) && (
          <p className="muted">Rows without court data range only between the original and middle assumptions.</p>
        )}
      </details>
    </section>
  );
}
