import type {
  AgingReport,
  BorrowingBase,
  ConcentrationReport,
  CovenantStatus,
  Firm,
  FirmDetail,
  PublicData,
  SimulationRun,
  Valuation,
} from "./types";

const BASE_URL: string =
  import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

// The API reports errors two ways: a plain message, or (for invalid input)
// a list of problems. This turns either into one readable string.
function describeError(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { msg?: string }) => d.msg ?? "invalid input")
      .join("; ");
  }
  return `Request failed with status ${status}`;
}

async function get<T>(path: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`);
  } catch {
    throw new Error(`Could not reach the API at ${BASE_URL}. Is it running?`);
  }
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    throw new Error(describeError(response.status, body));
  }
  return (await response.json()) as T;
}

export const listFirms = () => get<Firm[]>("/firms");
export const getFirm = (id: number) => get<FirmDetail>(`/firms/${id}`);
export const getValuation = (id: number) =>
  get<Valuation>(`/firms/${id}/valuation`);
export const getBorrowingBase = (id: number) =>
  get<BorrowingBase>(`/firms/${id}/borrowing-base`);
export const getCovenantStatus = (id: number) =>
  get<CovenantStatus>(`/firms/${id}/covenant-status`);
export const getConcentration = (id: number) =>
  get<ConcentrationReport>(`/firms/${id}/concentration`);
export const getAging = (id: number) => get<AgingReport>(`/firms/${id}/aging`);

// params are the correlation settings, such as { mass_tort_correlation: 0.3 }.
export const getSimulation = (id: number, params: Record<string, number>) => {
  const query = new URLSearchParams(
    Object.entries(params).map(([key, value]) => [key, String(value)]),
  ).toString();
  return get<SimulationRun>(
    `/firms/${id}/simulation${query ? `?${query}` : ""}`,
  );
};

// The PDF summary is a download, not JSON, so the dashboard links to it
// instead of fetching it. The API sends it as an attachment with a file name.
export const reportUrl = (id: number) => `${BASE_URL}/firms/${id}/report.pdf`;

// Public court data (Track B): the results, and the PDF report as a download.
export const getPublicData = () => get<PublicData>("/public-data");
export const publicReportUrl = () => `${BASE_URL}/public-data/report.pdf`;
