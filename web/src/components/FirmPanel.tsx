import { getFirm, reportUrl } from "../api";
import { useFirmData } from "../useFirmData";
import { Aging } from "./Aging";
import { Concentration } from "./Concentration";
import { CovenantAlerts } from "./CovenantAlerts";
import { Overview } from "./Overview";
import { Simulation } from "./Simulation";
import type { CaseSeed, CompareHandler } from "../types";

export function FirmPanel({ firmId, onCompare }: { firmId: number; onCompare: (seed: CaseSeed) => void }) {
  const { data, error, loading } = useFirmData(getFirm, firmId);

  if (error) return <p className="error">Could not load firm: {error}</p>;
  if (loading || data === null) return <p>Loading…</p>;

  // A row from either case table, plus where it came from, goes to the Compare a case form.
  const compare: CompareHandler = (c, which) =>
    onCompare({
      case_type: c.case_type,
      stage: c.stage,
      filed_date: c.filed_date,
      projected_fee: c.projected_fee,
      jurisdiction: c.jurisdiction,
      mdl_docket: c.mdl_docket,
      source: `${data.name}, ${which}`,
    });

  return (
    <>
      <h2>
        {data.name} ({data.state})
      </h2>
      <p className="subtitle">
        {data.case_count} cases
        {/* The report needs a credit facility, so only offer it when there is one. */}
        {data.facility !== null && (
          <a className="export-btn" href={reportUrl(firmId)}>
            Export PDF summary
          </a>
        )}
      </p>
      <CovenantAlerts firmId={firmId} />
      <Overview firmId={firmId} />
      <Simulation firmId={firmId} />
      <Concentration firmId={firmId} onCompare={compare} />
      <Aging firmId={firmId} onCompare={compare} />
    </>
  );
}