# Public-data validation, part 2: plan (written before any part-2 analysis)

Part 1 (`docs/public_data_validation_plan.md`, results in `docs/public_data_validation.md`) compared two numbers per group and found the model slower than federal cases for every case type, with recovery ranges too wide to fail. Part 2 makes the comparison sharper, tests the later stages, and measures what drives duration and outcome within each group. This plan is committed before any part-2 code runs, so the tests and pass marks cannot be tuned to the results. Results go in `docs/public_data_validation_2.md`.

Same data, cohort and groups as part 1: federal cases in C-5 scope filed from 2021-10-01, followed to 2026-09-30; transfers and remands censored; groups `pi`, `class_action`, `mass_tort` as defined in part 1.

## Test 3: the whole curve

Compare the model's share-still-open curve (lognormal, σ = 0.5) with the public Kaplan–Meier curve at every age from 0 to 60 months. The distance is the largest vertical gap between the two curves. The public curve is shown with 95% confidence bands (Greenwood's formula).

**Pass mark:** largest gap of 0.10 or less (10 percentage points).

## Test 4: fitted parameters

Fit a lognormal to each public group by maximum likelihood, treating censored cases as "at least this long". Report the fitted mean (in years) and σ with 95% confidence intervals, next to the model's mean and σ = 0.5. Also report how well a lognormal fits at all: the largest gap between the fitted lognormal and the Kaplan–Meier curve.

**Pass marks:**
- Mean: the model's mean is within ±50% of the fitted mean.
- Spread: the model's σ is within ±0.25 of the fitted σ.
- If the fitted lognormal is more than 0.05 away from the Kaplan–Meier curve at some age, the shape itself is a poor fit; the parameters are still reported but flagged, and the write-up says so.

The fitted mean extrapolates beyond the five-year window for slow groups; the write-up states how much of each group was still open at the end.

## Test 5: later stages (conditional survival)

The IDB does not record stages, so age stands in for stage:
- **discovery**: cases still open 12 months after filing;
- **settlement_talks**: cases still open 24 months after filing.

For each, estimate the remaining time to resolution (Kaplan–Meier from that age on) and compare its median with the model's stage mean converted to a median (× 0.8825): `pi` 1.2 / 0.5 years, `class_action` 2.5 / 1.0, `mass_tort` 3.5 / 1.5 (discovery / settlement_talks).

**Pass mark:** model median within 0.5× to 1.5× the public median, as in part 1. If the public median is not reached inside the window, the same rule as part 1 applies.

## Test 6: recovery, narrowed

Split voluntary dismissals by timing: one filed within 180 days of filing is treated as abandonment or refiling; one filed later is treated as a likely settlement. The **narrow estimate** is part 1's lower bound plus late voluntary dismissals, as a share of resolved cases.

**Pass mark:** the model's probability is within ±10 percentage points of the narrow estimate.

Also reported, with no pass mark: the plaintiff win rate among cases decided by judgment (JUDGMENT 1 or 3 among JUDGMENT 1, 2 or 3).

## Analysis A: what drives duration and outcome (descriptive, no pass marks)

Within each group, break cases down by:
- nature-of-suit code;
- how the case arrived: original filing, removed from state court, reopened or other (ORIGIN);
- court (the 10 districts with the most cases; the rest as "other");
- fiscal year of filing;
- pro se: any party without a lawyer (PROSE, added to the extract for this).

For each level: cases, Kaplan–Meier median and share open at 3 years, and outcome shares. Then a **Cox proportional-hazards model** per group with all five factors together, reporting hazard ratios with 95% confidence intervals (a ratio above 1 means faster resolution than the reference level, holding the other factors fixed). Levels with fewer than 200 cases are merged into "other".

## Analysis B: mass torts by MDL (descriptive)

For every MDL with at least 500 cases in the mass-tort group: its own Kaplan–Meier curve, median, share open at 3 years and outcome shares. The **typical MDL** is the median of the MDL medians, reported next to the pooled figure from part 1, so one large MDL no longer sets the result.

## Analysis C: what the uncertainty costs (descriptive)

Re-value the three demo firms with the valuation engine under alternative assumptions, through the existing `TransitionModel` interface:
- recovery at the public narrow estimate (Test 6) instead of the model's probabilities;
- durations at the fitted public means (Test 4).

Report each firm's present value, borrowing base and coverage ratio under each, next to the current figures.

## How results will be read

As in part 1: a pass means plausible for federal cases, not right for a funded portfolio; every miss is written up with size and direction; no assumption is changed in this step; selection bias, federal-only data and the five-year window are stated in the write-up. Analyses A to C carry no pass marks; they describe the data.

## Tools

`lifelines` (survival analysis: lognormal fitting, Cox models, Kaplan–Meier confidence bands) is added to `api/requirements.txt` at a pinned version. Part 1's own Kaplan–Meier function is checked against `lifelines` in a test.

## Addendum, 2026-12-13: paper closures (written after Analysis A, before this check runs)

Analysis A found that 13,011 mass-tort cases in S.D. Florida (MDL 2924) ended by statistical closing (DISP 18) on the day they were filed. A statistical closing is an administrative closure, not a resolution: the case can be reopened and its outcome is unknown. As this plan defined them, Tests 1 to 6 counted such cases (DISP 16, stayed, and 18, statistical closing) as resolved.

**Sensitivity check:** rerun the duration and recovery measures with DISP 16 and 18 also censored, treated like transfers ("at least this long"). The results are reported next to the registered ones and do not replace them:

- per group: closings among resolved cases, Kaplan–Meier median, share open at 3 years, Test 6's narrow estimate and the fitted lognormal σ (Test 4);
- Test 5 under both versions.

No pass mark changes.

## Addendum 2, 2026-12-13: how Analysis C uses the public figures (written before it runs)

Analysis C re-values the demo firms with the app's own valuation, borrowing-base and covenant code. Three points need settling before it runs:

- **Timing.** The plan says to use the fitted public means from Test 4, but Test 4 found the lognormal fits poorly for `pi` and `mass_tort`, so those means are not meaningful. Instead, each stage uses the public Kaplan–Meier median for that stage: Test 1's median from filing, and Test 5's remaining medians at 12 and 24 months. Each median becomes a mean using the model's own spread (mean = median × e^(σ²/2), σ = 0.5), so only the level changes.
- **Recovery.** The public data has no stages, so all of a case type's stage probabilities are multiplied by the same factor: Test 6's narrow estimate ÷ the model's probability at filing, capped at 100%.
- **The typical MDL.** Analysis B showed the pooled mass-tort figures mostly describe one MDL, so one more scenario sets mass-tort recovery to the typical MDL's (the median across MDLs of the narrow estimate) and leaves timing unchanged, because the typical MDL is at least as slow as the model.

The scenarios are: current model; public recovery; public timing; both together; and typical-MDL recovery for mass torts. For each firm the report gives present value, borrowing base, available credit, the coverage ratio and whether the covenant holds. It uses the registered public figures, not the sensitivity versions. No app assumption changes.
