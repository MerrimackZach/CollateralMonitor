# Recalibration: plan (written before any recalibration code)

**Recalibration** means updating the model's assumptions with evidence. Today every timing and recovery figure in `docs/assumptions.md` is illustrative. This plan replaces them, where the evidence supports it, with a blend of real court outcomes and the current assumption. Nothing changes until a person approves it.

The plan is committed before any recalibration code exists, so its rules and pass marks cannot be tuned to the results. Results go in `docs/recalibration.md`.

## What the backtest showed

From `docs/backtest.md`, committed before this plan:

- **Class actions and personal injury** end much sooner than the model says, at every freeze date.
- **Mass torts** have no steady rate. On 2024-09-30, all 39,462 open cases in one MDL (2885, 3M earplugs) ended within a year. A year later, only 5.3% of open mass torts ended in the next 12 months.
- **The spread is wrong too.** The model fixes it at σ = 0.5; public data fits about 1.5 for class actions and personal injury (Test 4). Changing only the average time cannot match both the 12- and 24-month results.

**This plan is not blind.** Those results cover the same cases and dates used below. The three dates' average outcomes by case type are known, so passes for class-action and personal-injury timing, and trouble with mass torts, are expected. What has not been computed is how any blend scores. The case and group counts below were looked up for this plan without looking at how the cases ended.

## What becomes real, and what does not

| Figure | After an approved recalibration |
|---|---|
| Time left until a case ends | a curve built from federal cases, blended with today's assumption |
| Chance of recovery | a rate from federal cases, blended with today's assumption |
| Monte Carlo timing and win chances | drawn from those curves and rates |
| Firms, cases and projected fees | still synthetic: fees are not public |
| Discount rate, advance rates, caps, correlations | unchanged: the court data says nothing about them |

## The public curves

An assumption belongs to a **cell**: one case type at one stage, nine in all. Each cell gets a **curve**, the share of its cases still open 1, 2, 3 ... months from now. A curve holds the typical time and the spread together, so σ no longer needs to be set separately.

**How a curve is built.** The app asks "this case is at this stage today, how long is left?", so the data is asked the same question:

1. Take every case open on a past **snapshot** date (September 30 of 2022, 2023, 2024 and so on, up to a year before the data ends).
2. Give it a stage by its age that day, as in the backtest: under 12 months `filed`, 12 to under 24 `discovery`, 24 or more `settlement_talks`.
3. Follow it to its end, or to the last day of data. Cases still open, and cases that moved to another court, count as "at least this long".
4. Stack all snapshots and compute the Kaplan–Meier curve for each cell.

A case open on two snapshots appears twice, at two ages. That is intended, and the group count below keeps it from counting as extra evidence.

**Recovery** for a cell is the share recovered (Test 6's definition) among its stacked cases that ended.

**Past the end of the data.** No curve can be followed for more than a few years. After its last month, a curve keeps ending at the average monthly rate of its last 12 months. This part is an assumption, not data: every proposal says how much of each curve it covers and shows the result if that rate were half as fast.

## The blend

**Credibility weighting** sets how far to move from what we assumed toward what the data shows:

> Z = n / (n + k)
> new = Z × public + (1 − Z) × original assumption

*Z* is the weight on the data, from 0 to 1. *n* measures how much evidence there is. *k* is how much evidence it takes to reach half weight. For timing, the blend is applied to the whole curve, month by month. Example with round numbers: n = 15 and k = 10 give Z = 0.6. If the public curve has 45% still open at 12 months and the original 99%, the blend has 0.6 × 45% + 0.4 × 99% = 66.6%.

**n counts groups, not cases.** A group is an MDL, or the court for a case with no MDL number. But a plain count is not enough: mass torts have more groups than class actions, yet one MDL holds almost half of them. So n is the **effective number of groups**:

> n = (total cases)² / (sum of each group's cases, squared)

Ten equal groups give 10. One huge group and nine tiny ones give barely more than 1. With data to 2026-09-30:

| Cell | Stacked cases | Groups | Effective groups (n) |
|---|---|---|---|
| `class_action`, `filed` / `discovery` / `settlement_talks` | 20,825 / 5,934 / 2,609 | 89 / 88 / 85 | 14.4 / 18.0 / 16.7 |
| `pi`, `filed` / `discovery` / `settlement_talks` | 57,634 / 17,163 / 6,419 | 94 / 94 / 92 | 39.2 / 21.8 / 6.7 |
| `mass_tort`, `filed` / `discovery` / `settlement_talks` | 201,728 / 125,727 / 71,175 | 118 / 78 / 58 | 4.4 / 4.1 / 6.6 |

Mass torts have by far the most cases and the least independent evidence, so they move the least.

**Always blend with the original assumptions.** The blend starts from version 1 (today's table), not from the last approved version. Each new court file repeats the older cases, so blending into the last version would count the same evidence again every time.

**A cell with no data** has Z = 0 and keeps its original assumption.

## Choosing k

*k* is chosen by what predicted best, using data to 2023-09-30 and to 2024-09-30 and scoring cases open on those dates over the next 12 months. Those outcomes all fall by 2025-09-30.

- **Values tried:** 0 (data only), 5, 10, 20, 40, 80, 160, and "never" (original assumptions only).
- **Two k values:** one for timing and one for recovery, each shared by all case types, so there is little room to overfit.
- **Score:** the Brier score, averaged over the three case types with equal weight and then over the two dates. Equal weight keeps mass torts from deciding alone.
- **Near-ties:** among values within 1% of the best score, take the largest k, the most cautious.

## Does the blend beat today's model?

With k fixed, the blend is built from data to 2025-09-30 and scored once on cases open that day (the backtest's cases: 123,746 before transfers are left out).

| Test | Question | Compared with |
|---|---|---|
| **Test 10** | Does the case end within 12 months? | today's stage model |
| **Test 11** | Does a case that ended within 12 months recover? | today's stage model |

**Pass mark, per case type:** a lower Brier score, with the 95% range of the difference entirely below zero (the same cluster bootstrap as the backtest: 2,000 redraws, seed 42). *Tie* and *miss* are defined as before.

**What the verdict decides.** A case type that passes Test 10 may have its timing recalibrated, and one that passes Test 11 its recovery. A tie or a miss keeps today's figures for that case type and that part. The results for all cases together are reported but decide nothing.

**Also reported, with no pass mark:** the calibration gap; the data-only blend (k = 0); the comparable-cases engine; and the 24-month result from 2024-09-30. The last one matters because Test 10 only checks the first 12 months of each curve.

## Assumption versions

| Rule | Detail |
|---|---|
| Version 1 | Today's table and σ = 0.5, stored as they are. It must reproduce every current figure to the cent. |
| Contents | For each cell: recovery chance, timing curve, public figure, n, Z and k. Also the data's end date and the source file's SHA-256 fingerprint. |
| Status | `proposed`, then `approved` or `rejected`. Who decided, when and why are stored with it. |
| In force | The most recently approved version. Every report states its number and date, including the PDF. |
| No edits | A version never changes once decided. Going back means approving a new version that copies an old one. |
| Out of date | A proposal compared against a version no longer in force cannot be approved; it has to be made again. |

This is also Track C's "editable, dated assumptions": a figure typed in by hand becomes a proposed version and follows the same path. The app has no sign-in yet, so the approver's name is typed in, not verified. The screen and the docs must say so.

## What a proposal shows before anyone approves

1. **Each assumption before and after:** recovery chance, median time left, and share ending within 12 and 24 months, beside the public figure, n and Z.
2. **Each demo firm before and after:** present value, borrowing base, available credit, coverage ratio, covenant status and simulated breach probability.
3. **What caused the change,** in three steps: the new way of discounting, then timing, then recovery.
4. **Warnings:** any firm whose borrowing base rises, any covenant status that changes, and any curve that relies heavily on its assumed tail.

**Increases need a written reason.** Faster endings and higher recovery raise present value, and so how much a firm can borrow. The evidence is all federal cases, not cases a funder vetted. Approving a version that raises any firm's borrowing base therefore requires a written reason, which is stored.

**Discounting.** Today a case is discounted at its single expected time. With a curve, the discount is averaged over every month the case might end. The two differ slightly even for the same curve, so that difference is shown on its own line.

**Simulation.** Each case's time is drawn from its cell's curve, using the same random draws as today, so before and after differ because of the assumptions and not the dice.

## When new data arrives

- **A new FJC file** (about once a year): rebuild the curves with the same k and create a proposal. The first proposal uses the file we already have, to 2026-09-30.
- **A new JPML report** (monthly, through Refresh): **no figures change.** These reports count pending cases per MDL. They do not say how long each case took or whether it recovered. If an MDL a firm holds changes its trend label or lane, the app shows a notice that the mass-tort assumptions deserve a look.
- **k and the pass marks** are revisited only in a dated addendum, when new outcomes exist to test them on.

## Order of work

1. Commit this plan.
2. Curves, effective groups and the blend, tested on small hand-made data first.
3. Choose k, then run Tests 10 and 11 once. Write up the result, whatever it is.
4. Let the engine value and simulate from curves, with version 1 reproducing every current figure.
5. Store versions, and build the proposal with its before-and-after tables.
6. Approval in the dashboard, and the version printed on the PDF.

If nothing passes in step 3, steps 4 to 6 still go ahead for hand-made versions, and version 1 stays in force.

## How results will be read

- A recalibrated figure describes federal cases, not a funded portfolio. Funded cases should recover more often and may take a different time to end.
- Age stands in for stage, so a firm whose own stages mean something else will not match these cells.
- A "class action" here is any case filed as one. Many end early in ways a funded class action would not.
- Recovery is counted among cases that ended. Cases that end sooner are over-represented, most of all in mass torts.
- The same cases appear at several dates, so Tests 10 and 11 are a check, not independent proof.
- **Next candidate, under its own plan:** a separate curve for each large MDL, since the comparable-cases engine, which starts from the MDL, beat the benchmark.
