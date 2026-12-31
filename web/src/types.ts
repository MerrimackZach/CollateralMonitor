// These mirror the API's replies. Money is a string because the API sends
// exact decimals as text, so no rounding happens until we display a value.

export interface Firm {
  id: number;
  name: string;
  state: string;
  demo: boolean; // a synthetic demo firm: read-only for analysts
}

export interface Facility {
  id: number;
  commitment_amount: string;
  outstanding_balance: string;
  min_coverage_ratio: string;
}

export interface FirmDetail extends Firm {
  case_count: number;
  facility: Facility | null;
}

export interface TypeValuation {
  case_type: string;
  case_count: number;
  projected_fee: string;
  expected_fee: string;
  present_value: string;
}

export interface Valuation {
  firm_id: number;
  case_count: number;
  discount_rate: string;
  total_projected_fee: string;
  total_expected_fee: string;
  total_present_value: string;
  by_type: TypeValuation[];
}

export interface TypeBorrowing {
  case_type: string;
  present_value: string;
  counted_value: string;
  borrowing_base: string;
}

export interface BorrowingBase {
  firm_id: number;
  total_present_value: string;
  counted_value: string;
  excluded_value: string;
  borrowing_base: string;
  commitment: string;
  outstanding: string;
  available_credit: string;
  coverage_ratio: string | null; // null when nothing is outstanding
  min_coverage_ratio: string;
  coverage_breached: boolean;
  borrowing_base_deficiency: string;
  by_type: TypeBorrowing[];
}

export interface GroupShare {
  name: string;
  case_count: number;
  present_value: string;
  share: number; // fraction of the firm's total, 0 to 1
  cap: number | null; // this group's limit from the loan terms; null when none
  over_cap: boolean;
}

export interface TopCase {
  rank: number;
  case_id: number; // for the Explain button
  case_type: string;
  stage: string;
  jurisdiction: string;
  filed_date: string;
  projected_fee: string;
  mdl_docket: string | null;
  present_value: string;
  share: number;
  over_cap: boolean; // above the single-case cap
}

// The concentration limits stored for the firm's credit facility.
export interface ConcentrationLimits {
  single_case: number | null;
  per_jurisdiction: number | null;
  by_case_type: Record<string, number>;
}

export interface ConcentrationReport {
  firm_id: number;
  total_present_value: string;
  limits: ConcentrationLimits | null; // null when the firm has no facility
  by_jurisdiction: GroupShare[];
  by_case_type: GroupShare[];
  top_cases: TopCase[];
}

export interface AgingBucket {
  label: string;
  min_years: number;
  max_years: number | null;
  case_count: number;
  present_value: string;
  by_stage: Record<string, number>;
}

export interface OldCase {
  rank: number;
  case_id: number; // for the Explain button
  case_type: string;
  stage: string;
  jurisdiction: string;
  filed_date: string;
  age_years: number;
  present_value: string;
  projected_fee: string;
  mdl_docket: string | null;
}

export interface AgingReport {
  firm_id: number;
  as_of: string;
  case_count: number;
  buckets: AgingBucket[];
  oldest_cases: OldCase[];
}

// Shares of simulated futures in each band of the outcome bar. They add up to 1.
export interface OutcomeBands {
  above_line: number;
  between: number;
  below_loan: number;
}

// The sampling noise around a simulated probability. A different seed would
// usually give a probability inside low to high (a 95% Wilson range).
export interface ProbabilityInterval {
  standard_error: number;
  low: number;
  high: number;
}

export interface SimulationRun {
  firm_id: number;
  phase2_present_value: string;
  n_scenarios: number;
  seed: number;
  correlations: Record<string, number>;
  mean: number;
  p10: number;
  p50: number;
  p90: number;
  outstanding_balance: number;
  shortfall_probability: number;
  shortfall_interval: ProbabilityInterval | null; // null when nothing is outstanding
  min_coverage_ratio: number;
  covenant_line: number;
  covenant_breach_probability: number; // before caps: raw value, a lower bound
  breach_interval: ProbabilityInterval | null; // null without a covenant line
  exact_breach_probability: number; // after the concentration caps: the headline
  exact_breach_interval: ProbabilityInterval | null;
  outcome_bands: OutcomeBands; // built from the exact figure
  bin_edges: number[]; // one more edge than there are bins
  bin_counts: number[];
  ranges: RangesSettings | null; // set when the table values were drawn too
}

// Assumption ranges (docs/assumption_ranges_plan.md).
export interface RangesSettings {
  win_concentration: number; // kappa
  duration_sigma: number;
  shared: boolean;
}

export type Level = "ok" | "watch" | "breach";

export type CheckKey =
  | "coverage"
  | "cushion"
  | "borrowing_base"
  | "simulated_breach";

export interface Check {
  key: CheckKey;
  level: Level;
}

export interface Cushion {
  covenant_line: string;
  amount: string; // negative when counted value is below the line
  share: number; // amount as a fraction of counted value
}

export interface AlertSimulation {
  n_scenarios: number;
  seed: number;
  correlations: Record<string, number>;
  breach_probability: number; // before caps
  breach_interval: ProbabilityInterval | null; // null without a covenant line
  exact_breach_probability: number; // after the caps; the alert uses its range
  exact_breach_interval: ProbabilityInterval | null;
}

export interface Thresholds {
  watch_cushion_share: number;
  watch_breach_probability: number;
}

export interface CovenantStatus {
  firm_id: number;
  level: Level; // the worst level among the checks
  checks: Check[];
  outstanding: string;
  counted_value: string;
  coverage_ratio: string | null; // null when nothing is outstanding
  min_coverage_ratio: string;
  borrowing_base: string;
  available_credit: string;
  borrowing_base_deficiency: string;
  cushion: Cushion | null;
  simulation: AlertSimulation | null;
  thresholds: Thresholds;
}

// ---------- public court data (Track B) ----------

export interface PublicCard {
  question: string;
  answer: string;
  confidence: string; // "Strong", "Moderate" or "Illustrative"
  why_confident: string;
  meaning: string;
}

export interface PublicComparison {
  case_type: string;
  measure: "median_months" | "open_3y" | "recovery";
  model: number;
  public: number | null; // null when the court-data median was not reached
}

export interface PublicCurve {
  case_type: string;
  months: number[];
  public: number[];
  public_low: number[];
  public_high: number[];
  model: number[];
}

export interface PublicMdl {
  mdl: string;
  litigation: string;
  short_name: string;
  cases: number;
  median_months: number | null;
  open_at_36_months: number;
  narrow_recovery: number | null;
  paper_closures: number | null;
  jpml_resolved_share: number | null;
  share_open: number[]; // month 0 to 60
}

export interface PublicData {
  cards: PublicCard[];
  findings: string[];
  comparisons: PublicComparison[];
  curves: PublicCurve[];
  mdls: PublicMdl[];
  typical_mdl: {
    median_months: number | null;
    open_at_36_months: number | null;
    narrow_recovery: number | null;
  };
}

// ---------- compare a case with public cases (Track D) ----------

export interface PublicChoice {
  value: string;
  label: string;
  cases: number;
}

export interface PublicOptions {
  nos: Record<string, PublicChoice[]>; // case type -> natures of suit
  courts: Record<string, PublicChoice[]>; // case type -> courts
  mdls: PublicChoice[];
}

export interface CompareRequest {
  case_type: "pi" | "class_action" | "mass_tort";
  filed_date: string; // YYYY-MM-DD
  stage: "filed" | "discovery" | "settlement_talks";
  projected_fee: string;
  nos: number | null;
  district: string | null;
  mdl_docket: string | null;
  include_paper_closures: boolean;
}

export interface CompareFigure {
  value: number | null; // null: beyond what the data covers
  cases: number;
  few_cases: boolean; // fewer than 30 comparable cases behind it
}

export interface CompareValuation {
  probability: number;
  years: number;
  present_value: string;
  at_least_years: boolean;
}

export interface CompareResult {
  age_months: number;
  match_level: "mdl" | "nos_court" | "nos" | "case_type";
  match_description: string;
  comparable_cases: number;
  at_risk: number;
  median_months_left: number | null;
  follow_up_months: number;
  end_within: Record<"12" | "24" | "36", CompareFigure>;
  recovery: CompareFigure;
  outcomes: Record<string, number>;
  age_percentile: number | null;
  curve_months: number[];
  comparables_curve: number[];
  model_curve: number[];
  model: CompareValuation;
  comparables: CompareValuation | null;
}

// A portfolio case sent to the "Compare a case" form (Compare button on a firm's page).
export interface CaseSeed {
  case_type: string;
  stage: string;
  filed_date: string;
  projected_fee: string;
  jurisdiction: string; // two-letter state
  mdl_docket: string | null; // mass torts only
  source: string; // e.g. "Demo Firm Alpha, oldest case #1"
}

// What a case table hands to its Compare button: the row, and which list it is in.
export type CompareHandler = (
  row: Pick<CaseSeed, "case_type" | "stage" | "filed_date" | "projected_fee" | "jurisdiction" | "mdl_docket">,
  which: string,
) => void;

// ---------- MDL tracker (GET /public/mdl-tracker) ----------

export interface MdlTrackerRow {
  mdl: string;
  litigation: string;
  short_name: string;
  court: string | null; // null: not profiled in the federal court data
  pending: number;
  total: number;
  share_pending: number | null;
  pending_year_ago: number | null;
  change: number | null;
  change_pct: number | null;
  label: string; // Fast, Growing, Flat, Shrinking, New, Not enough history
  lane: string; // Emerging, Growing, Mature, Winding down
  first_listed: string;
  series: (number | null)[]; // pending at each of MdlTracker.report_dates
  recovery: number | null;
  recovery_cases: number | null;
  firm_cases: number;
  firm_value: string;
  firm_share: number; // of the firm's present value
}

export interface MdlTracker {
  latest_report: string;
  year_ago_report: string | null;
  report_dates: string[];
  mdls_tracked: number;
  pending_total: number;
  change_total: number;
  firm_id: number | null;
  firm_name: string | null;
  firm_value_total: string | null;
  firm_share_in_mdls: number | null;
  firm_share_untracked: number | null;
  plan: string;
  rows: MdlTrackerRow[];
}

// ---------- Data pipeline (GET /public/pipeline) ----------

export interface PipelineSource {
  id: string; // jpml, idb, tables, courts, demo
  name: string;
  count: string; // "20 reports"
  as_of: string | null;
  freshness: number; // ring fill, 0 to 1
  status: "fresh" | "aging" | "stale" | "reference" | "live";
  feeds: string[]; // the dashboard views it feeds
  detail: string | null;
}

export interface RefreshState {
  status: "idle" | "running" | "done" | "error";
  step: number; // 0 to 4
  progress: number; // 0 to 1
  message: string;
  new_reports: string[];
  error: string | null;
  changes: PipelineChange[];
  checked_at: string | null; // last successful check (UTC)
  latest_report: string | null;
  last_run: LastRun | null; // remembered across restarts
}

export interface PipelineChange {
  mdl: string;
  name: string;
  label_from: string | null; // null: the MDL only now reached the tracker
  label_to: string;
  lane_from: string | null;
  lane_to: string;
}

export interface LastRun {
  status: "done" | "error";
  finished_at: string;
  message: string;
  new_reports: string[];
  changes: PipelineChange[];
}

export interface Pipeline {
  sources: PipelineSource[];
  refresh: RefreshState;
}

// ---------- assumption versions and the lending range (recalibration, step 6b) ----------

export interface AssumptionVersion {
  id: number;
  status: "approved" | "proposed" | "rejected";
  description: string;
  created_at: string;
  based_on: number | null;
  data_end: string | null;
  k_timing: string | null;
  k_recovery: string | null;
  decided_by: string | null;
  decided_at: string | null;
  reason: string | null;
  proposed_by: string | null; // the account that proposed it from the dashboard
  in_force: boolean;
}

// One cell of a version (GET /assumptions/{id}/cells): text numbers, so nothing is rounded.
export interface AssumptionCell {
  case_type: string;
  stage: string;
  probability: string;
  years: string;
  measured_timing: boolean; // timing measured from court data: its years can't be typed in
  edit: Record<string, { from: string; to: string }> | null;
}

// One change in a proposal (POST /assumptions/edits).
export interface CellEdit {
  case_type: string;
  stage: string;
  probability?: string;
  years?: string;
}

// One firm under one set of assumptions (engine/review.py FirmFigures).
export interface FirmFigures {
  present_value: string;
  borrowing_base: string;
  available_credit: string;
  coverage_ratio: string | null;
  covenant_level: Level;
  breach_probability: number | null;
}

export interface CellChange {
  case_type: string;
  stage: string;
  recovery_before: string;
  recovery_after: string;
  median_years_before: number;
  median_years_after: number;
  ended_12_before: number;
  ended_12_after: number;
  ended_24_before: number;
  ended_24_after: number;
  timing_changed: boolean;
  recovery_changed: boolean;
  public_recovery: number | null;
  public_ended_12: number | null;
  public_ended_24: number | null;
  n_timing: number | null;
  n_recovery: number | null;
  z_timing: number | null;
  z_recovery: number | null;
  data_months: number | null;
  open_at_data_end: number | null;
  tail_warning: boolean;
}

export interface StepEffect {
  step: "discounting" | "timing" | "recovery";
  present_value: string;
  borrowing_base: string;
}

export interface FirmReview {
  firm_id: number;
  name: string;
  outstanding: string;
  before: FirmFigures;
  after: FirmFigures;
  steps: StepEffect[];
  half_tail_borrowing_base: string;
  safe_borrowing_base: string;
  watch: boolean;
  borrowing_base_rises: boolean;
  covenant_changes: boolean;
}

export interface ProposalReview {
  version_id: number;
  status: string;
  based_on: number;
  in_force: number;
  out_of_date: boolean;
  reason_required: boolean;
  cells: CellChange[];
  firms: FirmReview[];
  warnings: { kind: string; message: string }[];
  names_note: string;
}

export interface CellRange {
  case_type: string;
  stage: string;
  public_data: boolean;
  recovery: [string, string, string]; // safe, middle, aggressive
  ended_12: [number, number, number];
}

export interface RangePosition {
  position: number; // 0 safe, 50 middle, 100 aggressive
  borrowing_base: string;
  available_credit: string;
  shortfall: string;
  coverage_ratio: string | null;
  covenant_level: Level; // without the simulated breach check
  official: boolean;
}

export interface LendingRange {
  firm_id: number;
  version: number;
  outstanding: string;
  safe: FirmFigures;
  middle: FirmFigures;
  aggressive: FirmFigures;
  watch: boolean;
  in_order: boolean;
  cells: CellRange[];
  positions: RangePosition[];
  aggressive_note: string;
  slider_note: string;
  position_status_note: string;
}

// ---------- stress tests and sensitivity (docs/stress_tests.md) ----------

export interface StressResult {
  key: string;
  name: string;
  description: string;
  cases_affected: number;
  present_value: string;
  borrowing_base: string;
  available_credit: string;
  shortfall: string; // how far the loan is above the borrowing base
  coverage_ratio: string | null;
  covenant_level: Level; // without the simulated breach chance
  borrowing_base_change: string;
}

export interface StressReport {
  firm_id: number;
  version: number;
  outstanding: string;
  today: StressResult;
  scenarios: StressResult[];
  note: string;
}

export interface SensitivityFigures {
  borrowing_base: string;
  breach_probability: number | null;
}

export interface SensitivitySwing {
  key: string;
  name: string;
  worse_label: string;
  better_label: string;
  worse: SensitivityFigures;
  better: SensitivityFigures;
  borrowing_base_swing: string;
  breach_swing: number | null;
}

export interface SensitivityReport {
  firm_id: number;
  version: number;
  outstanding: string;
  today: SensitivityFigures;
  swings: SensitivitySwing[]; // widest borrowing-base swing first
  note: string;
}

// What-if screening (docs/screening.md): POST /firms/{id}/screen.
export interface ScreenRequest {
  case_type: "pi" | "class_action" | "mass_tort";
  stage: "filed" | "discovery" | "settlement_talks";
  filed_date: string;
  projected_fee: string;
  jurisdiction: string; // two capital letters, like NY
  mdl_docket: string | null; // mass torts only
  fee_share: string; // 0 to 1
  advance: string; // lent against the case, added to the loan balance
}

export interface ScreenCaseView {
  win_probability: string;
  years_remaining: string;
  net_fee: string;
  expected_fee: string;
  present_value: string;
  value_if_recovers: string;
  eligible: boolean;
}

export interface LoanFigures {
  present_value: string;
  counted_value: string;
  borrowing_base: string;
  outstanding: string;
  available_credit: string;
  shortfall: string; // how far the loan is above the borrowing base
  coverage_ratio: string | null;
  cushion: string | null;
  covenant_level: Level;
  breach_probability: number | null;
  breach_probability_ranges: number | null; // with assumption ranges
}

export interface ShareChange {
  key: "single_case" | "case_type" | "jurisdiction" | "mdl";
  label: string;
  before: number;
  after: number;
  limit: number | null;
  over_before: boolean;
  over_after: boolean;
}

export interface ScreenReport {
  firm_id: number;
  version: number;
  case: ScreenCaseView;
  advance: string;
  before: LoanFigures;
  after: LoanFigures;
  added_counted_value: string;
  added_borrowing_base: string;
  shares: ShareChange[];
  flags: string[];
  n_scenarios: number;
  note: string;
}

// The per-case view: GET /firms/{id}/cases/{case_id}/explain.
export interface ExplainStep {
  key: "projected_fee" | "fee_share" | "common_benefit" | "recovery" | "timing" | "maturity";
  label: string;
  factor: string | null; // what the previous value is multiplied by; null for the starting fee
  value: string;
  note: string;
}

export interface LoanSide {
  present_value: string;
  counted_value: string;
  borrowing_base: string;
  shortfall: string;
  coverage_ratio: string | null;
  p10: number | null;
  breach_probability: number | null;
  shortfall_probability: number | null;
}

export interface CaseExplanation {
  steps: ExplainStep[];
  present_value: string;
  rank: number;
  case_count: number;
  share_of_firm: number;
  win_probability: string;
  years_remaining: string;
  eligible: boolean;
  with_case: LoanSide | null; // null when the firm has no loan
  without_case: LoanSide | null;
  counted_value_added: string | null;
  borrowing_base_added: string | null;
  breach_rise_if_lost: number | null;
  p10_fall_if_lost: number | null;
}

// What a case table hands to its Explain button: the case's id, and which list it is in.
export type ExplainHandler = (caseId: number, which: string) => void;

// Sign-in (docs/security_plan.md): POST /auth/login and GET /auth/me.
export interface SignedInUser {
  id: number;
  email: string;
  role: "admin" | "analyst";
}

export interface SignIn {
  token: string;
  expires_at: string;
  user: SignedInUser;
}

// The CSV import (docs/case_import.md): POST /firms/{id}/import.
export interface ImportIssue {
  line: number; // the spreadsheet's line; 1 is the header, 0 the whole file
  column: string | null;
  message: string;
}

export interface ImportPreviewRow {
  line: number;
  case_type: string;
  stage: string;
  filed_date: string;
  projected_fee: string;
  jurisdiction: string;
  reference: string | null;
  mdl_docket: string | null;
  fee_share: string;
  stage_date: string | null;
}

export interface ImportResult {
  ok: boolean;
  saved: boolean;
  cases: number;
  imported: number;
  columns: Record<string, string>;
  errors: ImportIssue[];
  warnings: ImportIssue[];
  preview: ImportPreviewRow[];
}

// A firm's case as GET /firms/{id}/cases returns it: used to pick a case for a key date.
export interface FirmCase {
  id: number;
  case_type: string;
  stage: string;
  filed_date: string;
  projected_fee: string;
  jurisdiction: string;
  mdl_docket: string | null;
  fee_share: string;
  reference: string | null;
  stage_date: string | null;
}

// Key dates (GET /firms/{id}/key-dates, docs/key_dates.md).
export type KeyDateStatus = "past" | "soon" | "later";

export interface KeyDate {
  id: number;
  case_id: number;
  reference: string | null;
  case_type: string;
  stage: string;
  kind: string;
  kind_label: string;
  event_date: string;
  note: string | null;
  days_away: number; // negative once the date has passed
  status: KeyDateStatus;
  share_of_value: number; // the case's share of the firm's present value
  high_impact: boolean;
}

export interface KeyDates {
  firm_id: number;
  as_of: string;
  soon_days: number;
  high_impact_share: number;
  past: number;
  soon: number;
  later: number;
  high_impact_soon: number;
  dates: KeyDate[];
}
