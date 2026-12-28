# Synthetic firm study: results

The plan, written first: [firm_study_plan.md](firm_study_plan.md) (with addendum 1). 300 synthetic firms, each run with 10,000 futures, seed 42, the alert correlations and assumption version 1. Every number here comes from [firm_study/firms.csv](firm_study/firms.csv) (one row per firm) and [firm_study/analysis.csv](firm_study/analysis.csv) (every feature against every result), both written by `python -m app.firm_study`. The full run took 88 seconds (0.29 s per firm).

## The firms at a glance

- **The alert would warn for 121 of the 300 firms (40%)**, all through the simulated breach check. No firm is in breach on day one, because every loan is sized inside its borrowing base.
- **Breach chance:** median 1.1%. A quarter of firms are above 13.7%, a tenth above 25.3%, and 7 above 50% (highest 60.7%). 146 firms are under 1%.
- **Shortfall chance** (ending worth less than the loan): zero for 190 firms, 1% or more for 42, highest 15.5%.
- **P10 ÷ loan:** the median firm's bad-but-plausible outcome is 3.4 times its loan. Only 4 firms have a P10 below their loan.

| Group | Firms | Alert would warn | Median breach chance |
|---|---|---|---|
| 20 to 49 cases | 84 | 82% | 16.7% |
| 50 to 149 cases | 108 | 41% | 1.2% |
| 150 or more cases | 108 | 7% | 0.0% |
| Largest case under 10% of value | 102 | 0% | 0.0% |
| Largest case 10% to 20% | 75 | 24% | 0.9% |
| Largest case 20% or more | 123 | 84% | 14.6% |
| No class actions | 88 | 22% | 0.2% |
| Class actions under half of value | 123 | 17% | 0.1% |
| Class actions half of value or more | 89 | 91% | 19.5% |

## What drives breach risk

Each row is one feature. **Alone** is the Spearman rank correlation with the breach chance. **Holding others fixed** is the standardized regression coefficient: the change in breach chance, in percentage points, for a one-standard-deviation change in the feature. 95% ranges are from 2,000 bootstrap resamples.

| Feature | Alone | Holding others fixed | Verdict |
|---|---|---|---|
| Largest case's share | +0.84 (0.80 to 0.87) | +2.9 pts (0.4 to 5.9) | **raises** |
| Size (log of case count) | −0.75 (−0.79 to −0.69) | −2.6 pts (−3.7 to −1.4) | **lowers** |
| Class actions' share | +0.67 (0.59 to 0.73) | +1.7 pts (−0.5 to 3.7) | explained by other features |
| Expected years to resolution | +0.65 (0.57 to 0.71) | +6.8 pts (4.8 to 8.9) | **raises** |
| Utilization | +0.26 (0.15 to 0.36) | +2.4 pts (1.5 to 3.2) | **raises** |
| Largest state's share | +0.10 (−0.02 to 0.22) | −1.6 pts (−2.5 to −0.9) | **lowers** |
| Mass torts' share | +0.03 (−0.08 to 0.14) | −4.9 pts (−7.4 to −1.9) | **lowers** |
| Largest MDL's share | +0.09 (−0.03 to 0.20) | +1.0 pts (−1.8 to 3.0) | no clear effect |
| Months to maturity | −0.05 (−0.16 to 0.07) | −0.7 pts (−1.5 to 0.1) | no clear effect |

## What it means

**1. Lumpiness is the risk.** A portfolio is risky when a few outcomes decide it. Small firms and firms whose largest case is a big share of value are where the warnings are: 84% of firms whose largest case is 20% or more of value would get a warning, against none under 10%. Size lowers risk even holding everything else fixed, because more cases means more averaging.

**2. Class actions matter because they are big, not because they are class actions.** Alone, class-action share is one of the strongest signals (+0.67). Once the largest case's share and size are in the regression, its own effect is no longer clear. Class actions are the portfolio's biggest single fees (the generator gives them $500k to $15M), so they make firms lumpy. A lender should watch single-case concentration, whatever the case type.

**3. Slow portfolios are riskier, even with maturity priced in.** Expected years to resolution has the largest effect holding others fixed (+6.8 points). Mass-tort share *lowers* risk once timing is held fixed: mass torts are many small, similar cases, and their slowness is already counted in the years. Alone, mass-tort share shows nothing, because the two effects cancel.

**4. The rules size the loan, and that absorbs some risks.** Two of the plan's expectations failed in an instructive way:
- **Maturity has no clear effect.** A short maturity shrinks the present value and so the borrowing base, and every loan here is sized on that borrowing base. The maturity risk is priced in when the loan is set, so it doesn't show up as breach risk afterwards. (For Alpha and Bravo it did, because their loans were set before maturity counted.)
- **State concentration *lowers* breach risk.** The 25% state cap cuts a concentrated firm's counted value (the largest state's share and borrowing base ÷ present value correlate at −0.82), so the firm gets a smaller loan for the same portfolio. The cap is doing its job: concentration becomes a smaller loan instead of a higher breach chance.

**5. How much is lent still matters.** Utilization raises breach risk holding everything else fixed (+2.4 points per standard deviation, about 12 points of utilization). It also has the second-largest effect on P10 ÷ loan.

**The plan's expectations, checked:**

| Expected | Result |
|---|---|
| Class-action share raises breach risk | Alone yes; holding others fixed, it is the largest case's share that does |
| The largest case's share raises it | Yes |
| A shorter maturity raises it | No clear effect: priced in by loan sizing |
| Higher utilization raises it | Yes |
| Size lowers it | Yes |

## Shortfall and P10

- **Shortfall chance** has one clear driver holding others fixed: **class-action share** (raises). Maturity lowers it slightly. The other strong single-feature signals (size, largest case, years) are explained by each other.
- **P10 ÷ loan** is raised by the largest state's share (the smaller loan again) and by size and maturity. It is lowered by the largest case's share, utilization and expected years.

## Assumption ranges across 300 firms

- With ranges, **239 firms' breach chance goes up**, with a median change of +0.67 points.
- **Of the 7 firms starting at 50% or more, all 7 go down. Of the 293 starting below 50%, 239 go up**, 50 go down (mostly slow portfolios, see the last point) and 4 don't change. Bravo's pull toward 50% holds across the population.
- **16 firms move from under 5% to 5% or more,** so the alert's verdict would change for them if a lender treated the table values as uncertain.
- The ranges add the most for firms that are fast, heavily lent and concentrated in a state. They add the least for slow portfolios, where the timing range already lifts value (docs/assumption_ranges.md, point 4).

## Limits

- The firms come from the demo generator: its stage mix, fee ranges and timing. The study shows what those assumptions imply across many portfolios, not what real firms look like.
- The regression is linear on probabilities between 0 and 1, so the coefficients are average effects, not exact ones for any one firm. The Spearman column doesn't depend on that.
- Every loan is sized on today's borrowing base. Firms whose loans were set some other way, like Alpha and Bravo, can carry risks (maturity, for one) that this sizing hides.

**Testing:** 687 passing tests.
