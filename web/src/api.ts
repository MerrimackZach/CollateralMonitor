import type {
  AgingReport,
  AssumptionVersion,
  LendingRange,
  ProposalReview,
  CaseExplanation,
  ScreenReport,
  ScreenRequest,
  SensitivityReport,
  StressReport,
  BorrowingBase,
  CompareRequest,
  CompareResult,
  ConcentrationReport,
  CovenantStatus,
  Firm,
  FirmDetail,
  MdlTracker,
  Pipeline,
  PublicData,
  PublicOptions,
  RefreshState,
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

async function post<T>(path: string, body: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error(`Could not reach the API at ${BASE_URL}. Is it running?`);
  }
  if (!response.ok) {
    const data: unknown = await response.json().catch(() => null);
    throw new Error(describeError(response.status, data));
  }
  return (await response.json()) as T;
}

// Compare a case with public cases (Track D): the form's choices, and the comparison.
export const getPublicOptions = () => get<PublicOptions>("/public/options");
export const comparePublic = (body: CompareRequest) => post<CompareResult>("/public/compare", body);

// MDL tracker: momentum of the large MDLs, plus a firm's exposure when firmId is given.
export const getMdlTracker = (firmId: number | null) =>
  get<MdlTracker>(firmId === null ? "/public/mdl-tracker" : `/public/mdl-tracker?firm_id=${firmId}`);

// Data pipeline: the sources panel, and the real Refresh (runs in the background; poll getPipeline).
export const getPipeline = () => get<Pipeline>("/public/pipeline");
export const startRefresh = () => post<RefreshState>("/public/pipeline/refresh", {});

// Assumption versions (recalibration step 6b): the history, a proposal's review, and the decision.
export const listAssumptionVersions = () => get<AssumptionVersion[]>("/assumptions");
export const getProposalReview = (id: number) => get<ProposalReview>(`/assumptions/${id}/review`);
export const decideVersion = (id: number, decision: "approve" | "reject", decided_by: string, reason: string) =>
  post<AssumptionVersion>(`/assumptions/${id}/${decision}`, { decided_by, reason });

// A firm's safe, middle and aggressive borrowing base, and the 21 slider positions.
export const getLendingRange = (id: number) => get<LendingRange>(`/firms/${id}/lending-range`);

// Stress tests and one-at-a-time sensitivity for a firm (docs/stress_tests.md).
export const getStressTests = (id: number) => get<StressReport>(`/firms/${id}/stress-tests`);
export const getSensitivity = (id: number) => get<SensitivityReport>(`/firms/${id}/sensitivity`);

// What-if screening: a prospective case's effect on the loan, without saving it (docs/screening.md).
export const screenCase = (id: number, body: ScreenRequest) => post<ScreenReport>(`/firms/${id}/screen`, body);

// The model study PDF (assumption ranges and the synthetic firm study): a download, like the other reports.
export const modelStudyReportUrl = () => `${BASE_URL}/model-study/report.pdf`;

// The per-case view: why a case is worth what it is, and how much the loan leans on it.
export const getCaseExplanation = (firmId: number, caseId: number) =>
  get<CaseExplanation>(`/firms/${firmId}/cases/${caseId}/explain`);
