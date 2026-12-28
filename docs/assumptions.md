# Model Assumptions

All values are **illustrative** and chosen for a portfolio project built on synthetic
data. They are not drawn from any real firm, lender, or case outcomes.

## Stages

Cases in the collateral pool are in one of three active stages:
`filed`, `discovery`, `settlement_talks`. Resolved cases are not collateral.

## Probability of recovery (win or settlement)

| Case type    | filed | discovery | settlement_talks |
|--------------|-------|-----------|------------------|
| mass_tort    | 0.55  | 0.65      | 0.80             |
| class_action | 0.45  | 0.60      | 0.75             |
| pi           | 0.65  | 0.75      | 0.88             |

## Expected years until resolution

| Case type    | filed | discovery | settlement_talks |
|--------------|-------|-----------|------------------|
| mass_tort    | 5.0   | 3.5       | 1.5              |
| class_action | 4.0   | 2.5       | 1.0              |
| pi           | 2.0   | 1.2       | 0.5              |

## Valuation

- expected fee = probability of recovery x net fee
- net fee = projected fee x the firm's share x (1 - the common-benefit share, for cases in an MDL); see [borrowing_base_plan.md](borrowing_base_plan.md)
- present value = expected fee / (1 + discount rate) ^ years
- with a loan maturity date, only the value expected to arrive by maturity counts (the case's timing curve is cut off there); see [borrowing_base_plan.md](borrowing_base_plan.md)
- discount rate: 12% per year (`DEFAULT_DISCOUNT_RATE` in `api/engine/valuation.py`)

### Why 12%, and what it stands for

The 12% rate is a placeholder chosen for illustration, not a market rate or a
figure from any lender. It stands for what a dollar received later is worth
today to whoever is waiting for it: the time value of money plus the return a
lender needs for tying up its capital until the case resolves.

- The rate does not price the risk of losing. The win probabilities already do
  that, so loading loss risk into the rate as well would count it twice.
- A real lender would set the rate from its own cost of capital and required
  return, and might use different rates for different case types or durations.
- Higher rates lower present value, and the effect grows with time, so slow
  cases (mass torts) are the most sensitive to it. The post-build scenario
  analysis will measure how much the results move when the rate changes.
- It is one constant, so changing it updates valuation, borrowing base,
  simulation, the dashboard and the PDF together.

## Projected fee ranges per case (USD)

The projected fee is the whole contingency fee on the case, before any referral or co-counsel split or MDL assessment.

| Case type    | Low     | High       |
|--------------|---------|------------|
| mass_tort    | 10,000  | 80,000     |
| class_action | 500,000 | 15,000,000 |
| pi           | 15,000  | 400,000    |

## Lending terms (defaults)

| Case type    | Advance rate |
|--------------|--------------|
| mass_tort    | 0.30         |
| class_action | 0.35         |
| pi           | 0.45         |

- Concentration limit: no single case type may exceed 60% of the borrowing base
- Minimum collateral coverage ratio: 1.50

## Additional rules and notes

- Single-case concentration limit: no single case may exceed 10% of the borrowing base
- Coverage ratio = present value of eligible collateral / outstanding balance
- Fee units differ by type: a mass_tort or pi case is one claimant matter; a class_action
  case is an entire matter. Synthetic portfolios therefore contain many mass_tort and pi
  cases and only a few class actions.
- Probabilities and durations are point estimates in the valuation engine. The Monte Carlo
  phase will sample around them.

## Borrowing base rules

1. Each case counts at its present value.
2. Single-case cap: a case counts for at most 10% of total present value; the excess is excluded.
3. Case-type cap: a case type counts for at most 60% of total present value, after step 2.
4. Both caps are measured against total present value before any exclusions (a simplification).
5. A case type with no advance rate is ineligible and counts for nothing.
6. Borrowing base = sum over case types of (counted value x advance rate).
7. Available credit = max(0, min(borrowing base, commitment) - outstanding balance).

## Covenant rules

1. Coverage ratio = counted value (after concentration caps and eligibility) / outstanding balance.
2. The coverage covenant is breached when the ratio is below the facility's minimum. Exactly at the minimum is not a breach.
3. If nothing is outstanding, the ratio is undefined and there is no breach.
4. Borrowing base deficiency = max(0, outstanding balance - borrowing base). Commitment is not considered here.
5. In the simulation, the coverage test runs inside every simulated future: eligibility
   and the concentration caps are applied to that future's case values, in the order
   above, with each cap measured against that future's own total value (as rule 4 of
   the borrowing base rules measures it against total present value). The share of
   futures whose counted value ends below the covenant line is the exact breach
   probability (`api/engine/scenario_caps.py`). When cases lose, the total shrinks,
   so the winners left can hit a cap they were under before.
6. The share of futures whose raw value (before eligibility and caps) ends below the
   line is still reported as the "before caps" figure. Counted value is never more
   than raw value, so it is a lower bound; `docs/exact_covenant.md` compares the two.

## Jurisdiction cap

- Per-jurisdiction cap: no one jurisdiction may count for more than 25% of total present value.
- Order of caps: ineligible case types removed, then single-case cap, then jurisdiction cap, then case-type cap.
- A jurisdiction over its cap has every case in it reduced by the same percentage.

## Monitoring rules (covenant alerts)

These are monitoring choices for this project, not lender rules. They live in
`api/engine/monitoring.py` and the API reports them with every covenant status.

- Covenant line = minimum coverage ratio x outstanding balance (for example 1.5 x $3.0M = $4.5M).
- Cushion = counted value - covenant line. Cushion share = cushion / counted value.
  There is no cushion when nothing is outstanding or nothing counts.
- Warning ("watch") when the cushion share is below 15%. Exactly 15% is not a warning.
  The comparison uses the unrounded share.
- Warning when the upper end of the 95% range (Wilson) around the exact simulated
  covenant breach probability is 5% or more: a breach risk that high cannot be ruled
  out. A figure just under 5% therefore still warns when its range reaches 5% (Bravo:
  4.89%, range 4.48% to 5.33%). A smaller simulation has a wider range, so it would
  warn more readily; the alerts always run the same size. The simulation behind the
  alerts uses the moderate correlation setting (mass torts 0.30, class actions 0.20,
  PI independent), 10,000 scenarios and seed 42.
- A coverage covenant breach or a borrowing base deficiency is a "breach". The overall
  status is the worst of the checks.
- Outcome bands for the simulation chart: below the loan = shortfall probability
  (raw value, since repaying the loan draws on everything the firm collects);
  between the line and the loan = exact breach probability - shortfall probability;
  above the line = the rest. With a minimum ratio of 1 or more, every shortfall is
  also a breach, so the bands add up to 100%.
- Concentration flags compare each group's raw share of total present value with its
  cap, as stored for the firm's facility. A group exactly at its cap is not flagged.
  The borrowing base applies the caps in sequence (single case, then jurisdiction,
  then case type), so a flagged group may lose a little less value there than its
  raw share suggests.

## Simulation size

The simulation behind the dashboard, the covenant alerts and the PDF runs 10,000
scenarios with seed 42. The API accepts 100 to 200,000 (`scenarios=` on
`/firms/{id}/simulation`).

- Why 10,000: in the convergence study (`docs/convergence.md`, high correlation,
  seeds 42 to 46), 10,000 scenarios keeps every firm's breach probability on the same
  side of the 5% warning line on all five seeds (Bravo 5.65% to 6.49%, Alpha 3.19% to
  3.65%). At 1,000 scenarios Bravo's lowest seed fell to 5.10% and Alpha's highest
  reached 4.70%, and one run's 95% range (± 1.52 and ± 1.23 points) reaches across
  5%, so a different seed could flip a warning. These are the before-caps figures.
  With the caps applied, Bravo's moderate-correlation figure (4.89%, range 4.48% to
  5.33%) sits within sampling noise of 5% even at 10,000 scenarios, which is why the
  warning rule compares the upper end of the range with 5% rather than relying on the
  figure staying clear of the line.
- Why not more: 100,000 scenarios narrows the range about 3.2 times (Bravo's 95% range
  goes from ± 0.48 to ± 0.15 points) but takes about 10 times as long per run, and the
  dashboard runs one simulation per correlation setting plus one for the alerts. The
  exact covenant test replays each run's futures a second time to apply the caps,
  which doubles the time of a run (about 0.1 to 0.2 seconds for 300 cases) but keeps
  memory small at any size.
- Every simulated probability is shown with its 95% range for sampling noise (Wilson
  interval). The range covers the randomness of the simulation only, not errors in the
  assumptions above.
- A fixed seed makes every result reproducible: the same seed and settings always give
  the same numbers. A different seed gives slightly different numbers, usually inside
  the 95% range.

## Known interactions

Found by the property-based tests (`api/tests/test_properties.py`). Neither affects the
demo firms; both are recorded so they are known rather than rediscovered.

- **Adding a case can lower counted value when caps are tight and overlap.** The
  jurisdiction cap is applied before the case-type cap. A new case can take part of its
  jurisdiction's capped room, squeezing the cases already there, and then its own type
  cap can discard most of its share. Example (jurisdiction cap 40%, class-action cap
  5%): a CA class action ($400) and a NY PI case ($300) count $315; adding a NY class
  action ($400) lowers counted value to $243.57. A pinned test keeps this example. The
  right order for overlapping caps is a question for the practitioner review.
- **Case order can move counted value by one cent.** When a jurisdiction is over its
  cap, its cases are scaled by a fraction with many decimal places; adding them in a
  different order can move a total that sits exactly on a half cent by one cent. The
  dashboard and PDF show whole dollars, and no demo firm's borrowing base changes.

## MDLs for mass torts

Each synthetic mass tort is assigned to one of seven real MDL dockets (talc 2738, AFFF 2873, hair relaxer 3060, social media 3047, GLP-1 3094, Roundup 2741, 3M earplugs 2885), or to none, with the weights in `api/app/synthetic.py` (`MDLS`). The weights are illustrative, and a case's filing date is not checked against when its MDL was created. The MDL draw uses its own random generator, so adding it changed no other field of any case and no earlier figure. Existing databases are filled in by re-running the seed script.
