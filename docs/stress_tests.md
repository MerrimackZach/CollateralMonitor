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
