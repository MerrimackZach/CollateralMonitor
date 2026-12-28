# Assumption ranges: plan

Written 2026-12-27, before any firm's figures with ranges were worked out. The results go in `docs/assumption_ranges.md`; any change to this plan after that point gets a dated addendum at the end of this file.

## The question

Every simulated future today uses the table's numbers exactly: a personal injury case in discovery recovers 75% of the time and takes 1.2 years on average. Those numbers are estimates, and the backtest (docs/backtest.md) showed that the stage model's timing and recovery can be well off. **How much risk comes from not knowing the true assumptions** (*parameter uncertainty*), on top of the luck of individual cases?

## The rule

In each simulated future, before any case is drawn:

1. **Win chances.** Each table cell (case type × stage) gets its own win chance for that future, drawn from a **Beta distribution** whose average is the table value *p*:
   Beta(*p*·κ, (1 − *p*)·κ).
   κ ("kappa") is how many cases of evidence the table value is treated as resting on. A larger κ means a narrower range.
2. **Durations.** Each cell gets one multiplier for that future, drawn as exp(σ·*z* − σ²/2) with *z* standard normal. Its average is 1, so durations are right on average but can run long or short together. Every case in the cell has its time to resolution multiplied by it. That applies to cases with a recalibrated timing curve too.
3. Then each case is drawn exactly as now, with its cell's drawn win chance and multiplier.

**Shared within a cell.** If the table's 75% is wrong, it is wrong for every case it is applied to. So all cases in a cell share one drawn win chance per future, and that is what makes parameter uncertainty a portfolio risk. If each case drew its own, the errors would average out over a large portfolio. The study also reports that version, to show the difference.

**Same luck.** The parameter draws come from their own random generator. Each case's own luck and timing draws are exactly the ones the point-estimate run uses. So the gap between the two runs is caused only by the ranges.

## The settings

| Setting | Value | Why |
|---|---|---|
| κ, win chances | **10** | The recalibration backtest chose k = 10 as the weight on the table for recovery (docs/recalibration.md): the table counts as 10 cases of evidence. The same number sets the range. For *p* = 0.75 that is a standard deviation of about 13 points. |
| σ, durations | **0.5** | The backtest gave the table no weight for timing (k = 0), and the stage model's 12-month prediction was 5% against 46.9% observed. A wide range is honest: 95% of multipliers fall between about 0.33 and 2.4. |

**Sensitivity**, reported but not used anywhere else: κ ∈ {5, 10, 30} with σ = 0.5, and σ ∈ {0.25, 0.5} with κ = 10.

## What is reported

For each demo firm, with 10,000 futures, the alert correlations and seed 42, under the version in force, as of 2026-12-27 with maturity:

- the point-estimate run against the run with ranges: mean, P10, P50, P90, shortfall chance, and the exact breach chance with its 95% range;
- the version where each case draws its own win chance (not shared), for comparison;
- the sensitivity grid above.

**What would count as a finding:**
- if ranges move a firm's exact breach chance across the 5% watch threshold;
- if the shared version differs from the per-case version by more than its 95% ranges, which shows the risk is systematic.

## Where it shows

- An option on the simulation (`ranges=true`) and the Risk tab. The point estimate stays the default everywhere, so no existing figure changes.
- The screening result gets the breach chance with ranges beside the point figure, so screening numbers show as ranges.
- The model study PDF, together with the synthetic-firm study.

## Limits

- κ and σ are judgment informed by the backtest, not fitted. The sensitivity grid shows how much the answer depends on them.
- Ranges are independent across cells. A real error might hit related cells together (every mass tort cell, say); correlation already covers part of that.
- Fees are not given a range: the net fee is what the firm keeps if the case recovers, and its uncertainty is a separate question.

## Addendum 1 (2026-12-27, before the results were written up)

**Version.** The results in docs/assumption_ranges.md use assumption version 1, the version the tests use, so every figure there is pinned by a test. Version 2 is in force in the app database; the model study PDF will rerun the comparison under the version in force.

**Added split.** The results also split the effect into "win chances only" and "timing only" runs. These were not in the plan; they were added after seeing that the averages moved, to show why. They are reported as explanation, not as a finding.
