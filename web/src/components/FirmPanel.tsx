import { getFirm } from "../api";
import { useFirmData } from "../useFirmData";
import { Aging } from "./Aging";
import { Concentration } from "./Concentration";
import { Overview } from "./Overview";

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
      <Overview firmId={firmId} />
      <Concentration firmId={firmId} />
      <Aging firmId={firmId} />
    </>
  );
}