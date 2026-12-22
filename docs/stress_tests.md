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
