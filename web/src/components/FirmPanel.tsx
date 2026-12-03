import { getFirm } from "../api";
import { useFirmData } from "../useFirmData";
import { Aging } from "./Aging";
import { Concentration } from "./Concentration";
import { CovenantAlerts } from "./CovenantAlerts";
import { Overview } from "./Overview";
import { Simulation } from "./Simulation";

export function FirmPanel({ firmId }: { firmId: number }) {
  const { data, error, loading } = useFirmData(getFirm, firmId);

  if (error) return <p className="error">Could not load firm: {error}</p>;
  if (loading || data === null) return <p>Loading…</p>;

  return (
    <>
      <h2>
        {data.name} ({data.state})
      </h2>
      <p className="subtitle">{data.case_count} cases</p>
      <CovenantAlerts firmId={firmId} />
      <Overview firmId={firmId} />
      <Simulation firmId={firmId} />
      <Concentration firmId={firmId} />
      <Aging firmId={firmId} />
    </>
  );
}