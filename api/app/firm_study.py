"""Synthetic firm study (docs/firm_study_plan.md): build many firms, run every one, write a CSV.

No database: firms are built in memory from the same generator as the demo firms and run on the
engine alone, under assumption version 1, so the dashboard's firms are untouched and every figure
can be pinned by a test.

    python -m app.firm_study            # all 300 firms -> docs/firm_study/firms.csv
    python -m app.firm_study --firms 20 # a quick look
    python -m app.firm_study --analyze  # redo only the analysis, from the saved firms.csv
"""
from __future__ import annotations

import argparse
import csv
import math
import random
import time
from dataclasses import asdict, dataclass, fields
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np

from app.synthetic import JURISDICTIONS, fee_shares, generate_cases
from engine.borrowing_base import compute_borrowing_base
from engine.covenants import check_covenants
from engine.firm_analysis import Effect, analyze
from engine.inputs import CaseInput
from engine.monitoring import covenant_status
from engine.scenario_caps import CapRules
from engine.simulation import Ranges, build_sim_cases, simulate_portfolio
from engine.transition import LookupTransitionModel, TransitionModel
from engine.uncertainty import wilson_interval
from engine.valuation import DEFAULT_DISCOUNT_RATE, value_portfolio

N_FIRMS = 300
SEED_BASE = 10_000  # firm i's cases use generator seed 10,000 + i
MIN_CASES, MAX_CASES = 20, 600
NO_CLASS_ACTIONS = 0.30  # share of firms with none
MAX_CLASS_ACTIONS = 10
HOME_SHARE = (0.125, 0.80)  # chance a case is in the firm's home state
MATURITY_MONTHS = (18.0, 48.0)
UTILIZATION = (0.60, 1.00)  # share of today's borrowing base that is lent
COMMITMENT_UTILIZATION = Decimal("0.7")  # commitment = loan / 0.7
COMMON_BENEFIT = Decimal("0.20")  # as for the demo firms' MDL cases
MIN_COVERAGE = Decimal("1.50")
ADVANCE_RATES = {"mass_tort": Decimal("0.30"), "class_action": Decimal("0.35"), "pi": Decimal("0.45")}
CONCENTRATION_LIMITS = {
    "mass_tort": Decimal("0.60"), "class_action": Decimal("0.60"), "pi": Decimal("0.60"),
    "single_case": Decimal("0.10"), "per_jurisdiction": Decimal("0.25"), "per_mdl": Decimal("0.25"),
}
CORRELATIONS = {"mass_tort": 0.3, "class_action": 0.2, "pi": 0.0}  # the alert settings
N_SCENARIOS, SEED = 10_000, 42
WATCH = 0.05  # the alert warns when the breach range's upper end reaches this

OUT_DIR = Path(__file__).resolve().parents[2] / "docs" / "firm_study"
THOUSAND = Decimal("1000")


@dataclass(frozen=True)
class FirmTerms:
    commitment: Decimal
    outstanding: Decimal
    min_coverage_ratio: Decimal
    advance_rates: dict[str, Decimal]
    concentration_limits: dict[str, Decimal]


@dataclass(frozen=True)
class Draws:
    """What firm i was dealt, before anything is worked out."""

    n_cases: int
    class_actions: int
    mass_torts: int
    personal_injury: int
    home_state: str
    home_share: float
    maturity_months: float
    utilization: float


@dataclass(frozen=True)
class StudyFirm:
    index: int
    name: str
    draws: Draws
    cases: list[CaseInput]
    terms: FirmTerms


@dataclass(frozen=True)
class FirmRow:
    """One row of firms.csv: the firm's features, then its results."""

    firm: int
    # features
    n_cases: int
    class_action_share: float  # shares of present value
    mass_tort_share: float
    pi_share: float
    largest_case_share: float
    top_state_share: float
    top_mdl_share: float  # 0 when no case is in an MDL
    maturity_months: float
    utilization: float
    value_weighted_years: float  # expected years to resolution, weighted by expected fee
    # results
    present_value: float
    borrowing_base: float
    loan: float
    coverage_ratio: float
    p10_to_loan: float
    shortfall: float
    breach: float  # exact, after the caps
    breach_high: float  # upper end of its 95% range
    watch: bool  # the alert would warn
    covenant_level: str
    breach_ranges: float  # with assumption ranges


def _thousands(v: Decimal) -> Decimal:
    return (v / THOUSAND).quantize(Decimal(1), rounding=ROUND_HALF_UP) * THOUSAND


def draw(index: int) -> Draws:
    """Firm i's features, in a fixed order from its own generator (docs/firm_study_plan.md)."""
    rng = random.Random(f"firm-study:{index}")
    n = round(math.exp(rng.uniform(math.log(MIN_CASES), math.log(MAX_CASES))))
    no_class = rng.random() < NO_CLASS_ACTIONS
    class_actions = rng.randint(1, MAX_CLASS_ACTIONS)  # drawn either way, so later draws never shift
    class_actions = 0 if no_class else class_actions
    mass_share = rng.random()
    home_share = rng.uniform(*HOME_SHARE)
    maturity = rng.uniform(*MATURITY_MONTHS)
    utilization = rng.uniform(*UTILIZATION)
    rest = n - class_actions
    mass = round(mass_share * rest)
    return Draws(n, class_actions, mass, rest - mass, JURISDICTIONS[index % len(JURISDICTIONS)],
                 home_share, maturity, utilization)


def build(index: int, model: TransitionModel | None = None) -> StudyFirm:
    """Firm i as the engine sees it: its cases, then a loan sized on today's borrowing base."""
    model = model or LookupTransitionModel()
    d = draw(index)
    name = f"Study Firm {index:03d}"
    records = generate_cases(
        {"mass_tort": d.mass_torts, "class_action": d.class_actions, "pi": d.personal_injury}, SEED_BASE + index)
    states = random.Random(f"firm-study-state:{index}")  # its own stream: the generator's draws stay the same
    shares = fee_shares([r.case_type for r in records], name)
    cases = []
    for r, share in zip(records, shares):
        home = states.random() < d.home_share
        other = states.choice(JURISDICTIONS)  # drawn either way
        cases.append(CaseInput(
            r.case_type, r.stage, r.filed_date, r.projected_fee, d.home_state if home else other,
            r.mdl_docket, fee_share=share,
            common_benefit_share=COMMON_BENEFIT if r.mdl_docket else Decimal(0),
            months_to_maturity=d.maturity_months,
        ))
    valuations = value_portfolio(cases, model).case_valuations
    base = compute_borrowing_base(cases, valuations, advance_rates=ADVANCE_RATES,
                                  concentration_limits=CONCENTRATION_LIMITS, commitment=Decimal("1e15"),
                                  outstanding=Decimal(0))
    loan = _thousands(base.borrowing_base * Decimal(str(d.utilization)))
    commitment = max(_thousands(loan / COMMITMENT_UTILIZATION), loan)
    terms = FirmTerms(commitment, loan, MIN_COVERAGE, ADVANCE_RATES, CONCENTRATION_LIMITS)
    return StudyFirm(index, name, d, cases, terms)


def _share(part: Decimal, total: Decimal) -> float:
    return float(part / total) if total > 0 else 0.0


def _top(values: dict, total: Decimal) -> float:
    return _share(max(values.values()), total) if values else 0.0


def measure(firm: StudyFirm, model: TransitionModel | None = None, *, n_scenarios: int = N_SCENARIOS,
            seed: int = SEED) -> FirmRow:
    """Every feature and result for one firm."""
    model = model or LookupTransitionModel()
    cases, terms = firm.cases, firm.terms
    valuations = value_portfolio(cases, model).case_valuations
    pv = [v.present_value for v in valuations]
    total = sum(pv, Decimal(0))
    by_type: dict[str, Decimal] = {}
    by_state: dict[str, Decimal] = {}
    by_mdl: dict[str, Decimal] = {}
    for c, v in zip(cases, pv):
        by_type[c.case_type] = by_type.get(c.case_type, Decimal(0)) + v
        by_state[c.jurisdiction] = by_state.get(c.jurisdiction, Decimal(0)) + v
        if c.mdl_docket:
            by_mdl[c.mdl_docket] = by_mdl.get(c.mdl_docket, Decimal(0)) + v
    weights = [float(v.expected_fee) for v in valuations]
    years = [float(model.outlook(c).years_remaining) for c in cases]
    weighted_years = sum(w * y for w, y in zip(weights, years)) / sum(weights) if sum(weights) > 0 else 0.0

    base = compute_borrowing_base(cases, valuations, advance_rates=terms.advance_rates,
                                  concentration_limits=terms.concentration_limits, commitment=terms.commitment,
                                  outstanding=terms.outstanding)
    cov = check_covenants(base, outstanding=terms.outstanding, min_coverage_ratio=terms.min_coverage_ratio)
    sim_cases = build_sim_cases(cases, model)

    def simulate(ranges):
        return simulate_portfolio(
            sim_cases, n_scenarios, seed, float(DEFAULT_DISCOUNT_RATE), float(terms.outstanding),
            correlations=CORRELATIONS, min_coverage_ratio=float(terms.min_coverage_ratio),
            cap_rules=CapRules.from_terms(terms.advance_rates, terms.concentration_limits), ranges=ranges)

    point = simulate(None)
    _, high = wilson_interval(point.exact_breach_probability, point.n_scenarios)
    status = covenant_status(
        counted_value=base.counted_value, outstanding=terms.outstanding, min_coverage_ratio=terms.min_coverage_ratio,
        coverage_breached=cov.coverage_breached, borrowing_base_deficiency=cov.borrowing_base_deficiency,
        breach_range_high=high)
    loan = float(terms.outstanding)
    return FirmRow(
        firm=firm.index, n_cases=len(cases),
        class_action_share=_share(by_type.get("class_action", Decimal(0)), total),
        mass_tort_share=_share(by_type.get("mass_tort", Decimal(0)), total),
        pi_share=_share(by_type.get("pi", Decimal(0)), total),
        largest_case_share=_share(max(pv), total) if pv else 0.0,
        top_state_share=_top(by_state, total), top_mdl_share=_top(by_mdl, total),
        maturity_months=firm.draws.maturity_months, utilization=firm.draws.utilization,
        value_weighted_years=weighted_years,
        present_value=float(base.total_present_value), borrowing_base=float(base.borrowing_base), loan=loan,
        coverage_ratio=float(cov.coverage_ratio) if cov.coverage_ratio is not None else 0.0,
        p10_to_loan=point.p10 / loan if loan > 0 else 0.0,
        shortfall=point.shortfall_probability, breach=point.exact_breach_probability, breach_high=high,
        watch=high >= WATCH, covenant_level=status.level,
        breach_ranges=simulate(Ranges()).exact_breach_probability,
    )


def run_study(n_firms: int = N_FIRMS, **kw) -> list[FirmRow]:
    model = LookupTransitionModel()
    return [measure(build(i, model), model, **kw) for i in range(n_firms)]


def write_rows(rows: list[FirmRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    names = [f.name for f in fields(FirmRow)]
    with path.open("w", newline="") as fh:
        out = csv.DictWriter(fh, fieldnames=names)
        out.writeheader()
        for row in rows:
            d = asdict(row)
            out.writerow({k: (f"{v:.6f}" if isinstance(v, float) else v) for k, v in d.items()})


def read_rows(path: Path) -> list[FirmRow]:
    kinds = {f.name: f.type for f in fields(FirmRow)}
    convert = {"int": int, "float": float, "str": str, "bool": lambda v: v == "True"}
    with path.open() as fh:
        return [FirmRow(**{k: convert[kinds[k]](v) for k, v in r.items()}) for r in csv.DictReader(fh)]


# The analysis (docs/firm_study_plan.md). Personal injury's share is left out of the regression: the three
# type shares add up to 1, so any two say everything. Case count enters as its log (addendum 1).
FEATURES = {
    "log_cases": lambda r: math.log(r.n_cases),
    "class_action_share": lambda r: r.class_action_share,
    "mass_tort_share": lambda r: r.mass_tort_share,
    "largest_case_share": lambda r: r.largest_case_share,
    "top_state_share": lambda r: r.top_state_share,
    "top_mdl_share": lambda r: r.top_mdl_share,
    "maturity_months": lambda r: r.maturity_months,
    "utilization": lambda r: r.utilization,
    "value_weighted_years": lambda r: r.value_weighted_years,
}
RESULTS = {
    "breach": lambda r: r.breach,
    "shortfall": lambda r: r.shortfall,
    "p10_to_loan": lambda r: r.p10_to_loan,
    "ranges_change": lambda r: r.breach_ranges - r.breach,  # what assumption ranges add to the breach chance
}


@dataclass(frozen=True)
class RangesSummary:
    """Assumption ranges across the firms (the plan's analysis point 3)."""

    firms: int
    raised: int  # firms whose breach chance went up with ranges
    median_change: float
    raised_below_half: int  # of the firms starting under 50%, how many went up
    below_half: int
    lowered_above_half: int  # of the firms starting at 50% or more, how many went down
    above_half: int
    watch_point: int  # firms the alert would warn for, table values
    watch_ranges_crossing: int  # firms under 5% with table values but at 5% or more with ranges


def ranges_summary(rows: list[FirmRow]) -> RangesSummary:
    change = [r.breach_ranges - r.breach for r in rows]
    below = [r for r in rows if r.breach < 0.5]
    above = [r for r in rows if r.breach >= 0.5]
    return RangesSummary(
        firms=len(rows), raised=sum(c > 0 for c in change), median_change=float(np.median(change)) if rows else 0.0,
        raised_below_half=sum(r.breach_ranges > r.breach for r in below), below_half=len(below),
        lowered_above_half=sum(r.breach_ranges < r.breach for r in above), above_half=len(above),
        watch_point=sum(r.watch for r in rows),
        watch_ranges_crossing=sum(r.breach < WATCH <= r.breach_ranges for r in rows),
    )


def study_effects(rows: list[FirmRow], **kw) -> list[Effect]:
    features = {k: np.array([f(r) for r in rows]) for k, f in FEATURES.items()}
    results = {k: np.array([f(r) for r in rows]) for k, f in RESULTS.items()}
    return analyze(features, results, **kw)


def write_effects(effects: list[Effect], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    names = [f.name for f in fields(Effect)] + ["verdict"]
    with path.open("w", newline="") as fh:
        out = csv.DictWriter(fh, fieldnames=names)
        out.writeheader()
        for e in effects:
            d = {k: (f"{v:.6f}" if isinstance(v, float) else v) for k, v in asdict(e).items()}
            out.writerow(d | {"verdict": e.verdict})


def print_findings(effects: list[Effect], summary: RangesSummary) -> None:
    for result in RESULTS:
        print(f"\n{result}:")
        for e in sorted((e for e in effects if e.result == result), key=lambda e: -abs(e.coefficient)):
            print(f"  {e.feature:22} coef {e.coefficient:+.4f} ({e.coefficient_low:+.4f} to {e.coefficient_high:+.4f})"
                  f"  spearman {e.spearman:+.2f} ({e.spearman_low:+.2f} to {e.spearman_high:+.2f})  {e.verdict}")
    print(f"\n{summary}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--firms", type=int, default=N_FIRMS)
    parser.add_argument("--out", type=Path, default=OUT_DIR / "firms.csv")
    parser.add_argument("--analyze", action="store_true", help="skip the run: analyze the saved firms.csv")
    parser.add_argument("--boot", type=int, default=2_000, help="bootstrap resamples")
    args = parser.parse_args(argv)
    start = time.perf_counter()
    if args.analyze:
        rows = read_rows(args.out)
    else:
        rows = run_study(args.firms)
        write_rows(rows, args.out)
        took = time.perf_counter() - start
        watch = sum(r.watch for r in rows)
        print(f"{len(rows)} firms in {took:.0f}s ({took / max(len(rows), 1):.2f}s each) -> {args.out}")
        print(f"alert would warn for {watch} ({watch / max(len(rows), 1):.0%})")
    effects = study_effects(rows, n_boot=args.boot)
    write_effects(effects, args.out.with_name("analysis.csv"))
    print_findings(effects, ranges_summary(rows))


if __name__ == "__main__":
    main()

