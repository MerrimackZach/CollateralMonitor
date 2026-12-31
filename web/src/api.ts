import type {
  AgingReport,
  AssumptionCell,
  AssumptionVersion,
  CellEdit,
  FirmCase,
  KeyDate,
  KeyDates,
  LendingRange,
  ProposalReview,
  CaseExplanation,
  ImportResult,
  SignIn,
  SignedInUser,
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

// In development the dashboard (port 5173) calls the API on port 8000. A production build is served by the API
// itself (app/dashboard.py), so it calls its own address: "" makes every request relative, which is what lets
// one tunnel address carry both.
const BASE_URL: string =
  import.meta.env.VITE_API_URL ??
  (import.meta.env.PROD ? "" : "http://127.0.0.1:8000");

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

// ---------- sign-in (docs/security_plan.md) ----------
// The token lives in sessionStorage: it survives a page reload but is gone when the tab closes, and it is sent
// only to the API, in the Authorization header. On a 401 it is dropped and the app shows the sign-in screen.

const TOKEN_KEY = "collateral-monitor-token";
export const SIGNED_OUT_EVENT = "collateral-monitor-signed-out";

function storage(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null; // some browsers block storage; then the sign-in lasts until the page reloads
  }
}

let memoryToken: string | null = null;

export function getToken(): string | null {
  return storage()?.getItem(TOKEN_KEY) ?? memoryToken;
}

export function setToken(token: string | null): void {
  memoryToken = token;
  const s = storage();
  if (!s) return;
  if (token) s.setItem(TOKEN_KEY, token);
  else s.removeItem(TOKEN_KEY);
}

function authHeaders(): Record<string, string> {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

// One place every request goes through: adds the token, turns errors into messages, and signs out on a 401.
async function request(path: string, init: RequestInit = {}): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      ...init,
      headers: { ...authHeaders(), ...(init.headers as Record<string, string> | undefined) },
    });
  } catch {
    throw new Error(
      `Could not reach the API at ${BASE_URL || window.location.origin}. Is it running?`,
    );
  }
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    if (response.status === 401 && path !== "/auth/login") {
      setToken(null);
      window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
    }
    throw new Error(describeError(response.status, body));
  }
  return response;
}

async function get<T>(path: string): Promise<T> {
  return (await (await request(path)).json()) as T;
}

export const signIn = async (email: string, password: string): Promise<SignIn> => {
  const result = await post<SignIn>("/auth/login", { email, password });
  setToken(result.token);
  return result;
};
export const getMe = () => get<SignedInUser>("/auth/me");
export const signOut = () => setToken(null); // the token is only in this tab; dropping it signs out

// PDFs: a plain link can't carry the token, so fetch the file with it and hand the browser a download.
export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  const response = await request(path);
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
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
export const reportPath = (id: number) => `/firms/${id}/report.pdf`;

// Public court data (Track B): the results, and the PDF report as a download.
export const getPublicData = () => get<PublicData>("/public-data");
export const publicReportPath = "/public-data/report.pdf";

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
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

// Editable assumptions: a version's cells, a proposal made by typing new values, and withdrawing a proposal.
export const getVersionCells = (id: number) => get<AssumptionCell[]>(`/assumptions/${id}/cells`);
export const proposeEdit = (description: string, changes: CellEdit[]) =>
  post<AssumptionVersion>("/assumptions/edits", { description, changes });
export async function withdrawVersion(id: number): Promise<void> {
  await request(`/assumptions/${id}`, { method: "DELETE" });
}

// A firm's safe, middle and aggressive borrowing base, and the 21 slider positions.
export const getLendingRange = (id: number) => get<LendingRange>(`/firms/${id}/lending-range`);

// A firm's cases, and its key dates (docs/key_dates.md).
export const getCases = (id: number) => get<FirmCase[]>(`/firms/${id}/cases`);
export const getKeyDates = (id: number) => get<KeyDates>(`/firms/${id}/key-dates`);
export const addKeyDate = (firmId: number, caseId: number, body: { kind: string; event_date: string; note: string }) =>
  post<KeyDate>(`/firms/${firmId}/cases/${caseId}/key-dates`, body);
export async function deleteKeyDate(firmId: number, dateId: number): Promise<void> {
  await request(`/firms/${firmId}/key-dates/${dateId}`, { method: "DELETE" });
}

// Stress tests and one-at-a-time sensitivity for a firm (docs/stress_tests.md).
export const getStressTests = (id: number) => get<StressReport>(`/firms/${id}/stress-tests`);
export const getSensitivity = (id: number) => get<SensitivityReport>(`/firms/${id}/sensitivity`);

// What-if screening: a prospective case's effect on the loan, without saving it (docs/screening.md).
export const screenCase = (id: number, body: ScreenRequest) => post<ScreenReport>(`/firms/${id}/screen`, body);

// The model study PDF (assumption ranges and the synthetic firm study): a download, like the other reports.
export const modelStudyReportPath = "/model-study/report.pdf";

// The per-case view: why a case is worth what it is, and how much the loan leans on it.
export const getCaseExplanation = (firmId: number, caseId: number) =>
  get<CaseExplanation>(`/firms/${firmId}/cases/${caseId}/explain`);

// The CSV import (docs/case_import.md): check a file, and save it only when asked.
export const importTemplatePath = "/import/template.csv";
export const importCases = (firmId: number, csv: string, stageNames: Record<string, string>, save: boolean) =>
  post<ImportResult>(`/firms/${firmId}/import`, { csv, stage_names: stageNames, save });

// A new firm and its loan. The maturity date, when given, is set on the new loan straight after.
export async function createFirm(body: {
  name: string;
  state: string;
  commitment_amount: string;
  outstanding_balance: string;
  maturity_date: string | null;
}): Promise<FirmDetail> {
  const { maturity_date, ...firm } = body;
  const created = await post<FirmDetail>("/firms", firm);
  if (maturity_date) {
    await request(`/firms/${created.id}/facility`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ maturity_date }),
    });
  }
  return created;
}
