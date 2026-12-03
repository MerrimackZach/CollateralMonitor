// These mirror the API's replies. Money is a string because the API sends
// exact decimals as text, so no rounding happens until we display a value.

export interface Firm {
  id: number;
  name: string;
  state: string;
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
}

export interface TopCase {
  rank: number;
  case_type: string;
  stage: string;
  jurisdiction: string;
  present_value: string;
  share: number;
}

export interface ConcentrationReport {
  firm_id: number;
  total_present_value: string;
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
  case_type: string;
  stage: string;
  jurisdiction: string;
  filed_date: string;
  age_years: number;
  present_value: string;
}

export interface AgingReport {
  firm_id: number;
  as_of: string;
  case_count: number;
  buckets: AgingBucket[];
  oldest_cases: OldCase[];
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
  min_coverage_ratio: number;
  covenant_line: number;
  covenant_breach_probability: number;
  bin_edges: number[]; // one more edge than there are bins
  bin_counts: number[];
}