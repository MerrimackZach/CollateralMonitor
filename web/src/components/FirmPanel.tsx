import { useState } from "react";
import { getCovenantStatus, getFirm, reportPath } from "../api";
import { DownloadButton } from "./DownloadButton";
import { HEADLINE, SYMBOL } from "../covenantWords";
import { useFirmData } from "../useFirmData";
import { Aging } from "./Aging";
import { CaseExplain } from "./CaseExplain";
import { Concentration } from "./Concentration";
import { CovenantAlerts } from "./CovenantAlerts";
import { KeyFigures } from "./KeyFigures";
import { LendingRange } from "./LendingRange";
import { Overview } from "./Overview";
import { Simulation } from "./Simulation";
import { ScreenTab } from "./ScreenTab";
import { StressTab } from "./StressTab";
import { SubTabs } from "./SubTabs";
import type { CaseSeed, CompareHandler, ExplainHandler } from "../types";

type FirmView = "summary" | "risk" | "stress" | "whatif" | "concentration" | "aging";
const FIRM_VIEWS: { id: FirmView; label: string }[] = [
  { id: "summary", label: "Summary" },
  { id: "risk", label: "Risk" },
  { id: "stress", label: "Stress" },
  { id: "whatif", label: "What if" },
  { id: "concentration", label: "Concentration" },
  { id: "aging", label: "Aging" },
];

// One firm: a header with its covenant status, the key figures, then one sub-tab at a time.
// The chosen sub-tab stays chosen when you switch firms.
export function FirmPanel({
  firmId,
  onCompare,
  version,
}: {
  firmId: number;
  onCompare: (seed: CaseSeed) => void;
  version: number | null; // the assumption version in force, shown in the header
}) {
  const [view, setView] = useState<FirmView>("summary");
  // The case being explained, and which list it came from. Cleared when the firm changes.
  const [explaining, setExplaining] = useState<{ firmId: number; caseId: number; source: string } | null>(null);
  const firm = useFirmData(getFirm, firmId);
  // Loaded once here and shared: the header badge, the key figures and the Summary checks all use it.
  // A firm without a credit facility has nothing to test, so this call fails for it; that's expected.
  const status = useFirmData(getCovenantStatus, firmId);

  if (firm.error) return <p className="error">Could not load firm: {firm.error}</p>;
  if (firm.loading || firm.data === null) return <p>Loading…</p>;
  const data = firm.data;
  const facility = data.facility;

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

  const explain: ExplainHandler = (caseId, which) => setExplaining({ firmId, caseId, source: which });
  const shown = explaining !== null && explaining.firmId === firmId ? explaining : null;

  return (
    <>
      <div className="firm-head">
        <div>
          <h2>
            {data.name} ({data.state})
            {status.data && (
              <span className={`level-badge ${status.data.level}`} role="status">
                {SYMBOL[status.data.level]} {HEADLINE[status.data.level]}
              </span>
            )}
          </h2>
          <p className="subtitle">
            {data.case_count} cases
            {version !== null && <span className="version-chip">Assumptions v{version}</span>}
          </p>
        </div>
        {/* The report needs a credit facility, so only offer it when there is one. */}
        {facility !== null && (
          <DownloadButton path={reportPath(firmId)} filename="firm-summary.pdf" label="Export PDF summary" />
        )}
      </div>

      {facility === null ? (
        <p className="muted">This firm has no credit facility, so there are no lending figures or covenants to show.</p>
      ) : status.error ? (
        <p className="error">Could not load covenant status: {status.error}</p>
      ) : status.data === null ? (
        <p>Loading…</p>
      ) : (
        <KeyFigures status={status.data} commitment={facility.commitment_amount} />
      )}

      <SubTabs label="Firm views" tabs={FIRM_VIEWS} value={view} onChange={setView} />

      {view === "summary" && facility !== null && <LendingRange firmId={firmId} />}
      {view === "summary" && status.data && <CovenantAlerts data={status.data} />}
      {view === "risk" && (
        <>
          <Overview firmId={firmId} />
          <Simulation firmId={firmId} />
        </>
      )}
      {view === "stress" &&
        (facility !== null ? (
          <StressTab firmId={firmId} />
        ) : (
          <p className="muted">Stress tests need a loan to test, and this firm has no credit facility.</p>
        ))}
      {view === "whatif" &&
        (facility !== null ? (
          <ScreenTab key={firmId} firmId={firmId} />
        ) : (
          <p className="muted">Screening needs a loan to screen against, and this firm has no credit facility.</p>
        ))}
      {shown && (view === "concentration" || view === "aging") && (
        <CaseExplain
          key={shown.caseId}
          firmId={firmId}
          caseId={shown.caseId}
          source={shown.source}
          onClose={() => setExplaining(null)}
        />
      )}
      {view === "concentration" && <Concentration firmId={firmId} onCompare={compare} onExplain={explain} />}
      {view === "aging" && <Aging firmId={firmId} onCompare={compare} onExplain={explain} />}
    </>
  );
}
