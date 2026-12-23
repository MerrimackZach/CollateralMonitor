# Stress tests

A stress test asks what the loan looks like if something specific goes wrong. Unlike the simulation, nothing is random: each scenario says exactly what happens, so each answer is one set of figures, not a range. The code is `api/engine/stress.py`, and the dashboard and `GET /firms/{id}/stress-tests` show the results.

## How a scenario is applied

- **Values come from the assumption version in force,** as on every other page.
- **A case that "loses" recovers nothing.** Its present value becomes zero, but it stays in the portfolio. The concentration caps are then worked out again on what is left. They are shares of the remaining value, so they tighten too, as they would under a real credit agreement.
- **"Pays later"** moves every payment the same number of years later, with the same recovery. Present value is discounted at (1 + 12%) to the power of minus the years (the rate in `docs/assumptions.md`), so two years later multiplies every case's present value by 1 / 1.12², about 0.797, a 20.3% fall.
- **Covenant status** uses the dashboard's checks (coverage, cushion, borrowing base) without the simulated breach chance. A scenario is a single known outcome, so a breach chance doesn't apply. That is why "today" can read ok where the dashboard reads watch: there, the watch comes from the simulation.
- **"Breach" in these tables is usually a borrowing base deficiency:** the loan is above the borrowing base, so the firm would have to pay down the difference. The coverage ratio is shown separately, against its 1.5x minimum.

## The scenarios

Each firm gets every scenario that touches at least one of its cases, in this order.

| Scenario | What happens | Why a lender asks |
|---|---|---|
| Largest case loses | The case with the highest present value recovers nothing. | Single-case concentration: one verdict can move the whole loan. |
| 3 largest cases lose | The three most valuable cases recover nothing. | A small number of large cases often carries the portfolio. |
| Largest MDL loses | Every case in the MDL docket holding the most value recovers nothing. | Cases in one MDL share a judge, rulings and settlement terms, so they win or lose together. |
| Every mass tort loses | All mass tort cases recover nothing. | Case-type concentration. |
| Every class action loses | All class action cases recover nothing. | Case-type concentration. |
| Every case pays 2 years later | Every case resolves two years later, with the same recovery. | Courts slow down; the loan is outstanding longer and the collateral is worth less today. |
| Severe | The three largest lose, and every other case pays two years later. | A bad year: concentration and delay together. |

Ties are broken the same way every time: between cases of equal value, the one listed first; between MDLs of equal value, the lower docket name.

## Sensitivity

A sensitivity test moves one input at a time, one notch worse and one notch better, with every other input at today's value. It then works out the borrowing base and the simulated breach chance again (10,000 scenarios, seed 42, as on the dashboard). The input whose results swing furthest is the one that most needs to be right. Drawn as bars sorted widest first, the result is a "tornado" chart. The code is `api/engine/sensitivity.py`, and `GET /firms/{id}/sensitivity` returns the results.

| Input | Worse | Better | What it can move |
|---|---|---|---|
| Discount rate | 16% instead of 12% | 8% | Present value, so the borrowing base and the breach chance. |
| Win chances | Every recovery chance 10% lower | 10% higher, at most 100% | Both. |
| Correlation | High (mass torts 0.6, class actions 0.4) | Independent (0) | The breach chance only: it changes how cases move together, not what each is worth. |
| Advance rates | Each 5 points lower | Each 5 points higher | The borrowing base only. The coverage covenant is measured on counted value, before advance rates. |

The advance rates are the lender's own setting, not an uncertain estimate. They are included to show how much of the borrowing base rests on that choice.

The steps are fixed sizes, not equally likely errors, so compare the bars as "what this notch is worth", not as a ranking of risks. The results are sorted by borrowing base swing; each also reports its breach swing, because the two measures rank the inputs differently.

## Results for the demo firms (assumptions version 2, December 22, 2026)

### Scenarios: borrowing base, and how far the loan would be over it

| Scenario | Alpha ($1.5M loan) | Bravo ($3.0M loan) | Charlie ($8.0M loan) |
|---|---|---|---|
| Today | $1.76M | $2.83M (over by $168k) | $11.45M |
| Largest case loses | $1.37M (over by $132k) | $2.32M (over by $677k) | $10.13M |
| 3 largest cases lose | $0.80M (over by $703k) | $1.91M (over by $1.09M) | $7.79M (over by $209k) |
| Largest MDL loses | $1.71M | $2.58M (over by $423k) | $11.27M |
| Every mass tort loses | $1.54M | $1.50M (over by $1.50M) | $10.74M |
| Every class action loses | $0.80M (over by $703k) | $2.02M (over by $975k) | $4.79M (over by $3.21M) |
| Every case pays 2 years later | $1.40M (over by $99k) | $2.26M (over by $742k) | $9.13M |
| Severe | $0.64M (over by $864k) | $1.52M (over by $1.48M) | $6.21M (over by $1.79M) |

- **Each firm's biggest risk is a few large class actions,** worth $2.2M to $5.1M each. Alpha's three largest cases are its three class actions, so those two scenarios are the same for Alpha.
- **One lost verdict puts Alpha's loan over its borrowing base.** Charlie absorbs any single loss but not the loss of all eight class actions.
- **MDL and mass tort losses hurt less than their size suggests,** because the caps and the 30% mass tort advance rate already discount them. Bravo is the exception: its mass torts are half its borrowing base.

### Sensitivity: worse notch to better notch

| Input | Alpha: borrowing base, breach chance | Bravo | Charlie |
|---|---|---|---|
| Advance rates | $1.53M to $1.99M; 7.4% either way | $2.43M to $3.23M; 5.9% either way | $10.0M to $12.9M; 0.8% either way |
| Win chances | $1.58M to $1.93M; 15.8% to 2.5% | $2.55M to $3.12M; 14.9% to 1.7% | $10.3M to $12.6M; 3.0% to 0.1% |
| Discount rate | $1.66M to $1.87M; 9.9% to 5.0% | $2.61M to $3.09M; 9.1% to 3.8% | $10.9M to $12.1M; 1.3% to 0.5% |
| Correlation | unchanged; 9.7% to 5.3% | unchanged; 13.2% to 0.3% | unchanged; 2.4% to 0.04% |

- **Advance rates move the borrowing base most,** but they are the lender's own choice and never move the breach chance.
- **Win chances matter most for risk:** a 10% error either way changes Alpha's breach chance sixfold, which is why the recalibration mattered.
- **Correlation moves only the breach chance, but a lot:** if Bravo's mass torts win and lose together, its breach chance rises from 0.3% to 13.2%.
