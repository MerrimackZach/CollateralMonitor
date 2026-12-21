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

## Addendum, 2026-12-16 (written before any recalibration code)

No recalibration result has been seen. For change 1, only case counts were looked up.

### 1. No case counts twice within a cell

"Stack all snapshots" could put one case in the same cell twice, because `settlement_talks` has no upper age limit. The rule is now: **within a cell, each case is used once, at its first snapshot there.** A case can still appear in different cells, because it answers a different question in each (how long was left when it was `filed`, and how long when it was in `discovery`).

This changes the case counts in the plan's table, with data to 2026-09-30:

| Cell | Cases before | Cases now | Effective groups now |
|---|---|---|---|
| `mass_tort`, `settlement_talks` | 71,175 | 57,771 | 5.7 |
| `class_action`, `settlement_talks` | 2,609 | 2,064 | 16.9 |
| `pi`, `settlement_talks` | 6,419 | 5,942 | 5.8 |

The three `filed` cells lose 0.1% or less, and `discovery` does not change. Two rules in the plan already prevent the other kinds of double counting: blends always start from the original assumptions, and groups rather than cases measure the evidence.

### 2. A lending range: safe, middle and aggressive

One borrowing base hides how unsure the assumptions are. Each firm is therefore valued three times:

| Case | Recovery used in each cell | Timing used in each cell |
|---|---|---|
| **Safe** | the lowest of the candidates | the slowest |
| **Middle** | the approved version | the approved version |
| **Aggressive** | the highest of the candidates | the fastest |

The **candidates** for a cell are the original assumption, the approved version, and the low and high ends of the public data. Those ends are the 10th and 90th percentiles when whole groups are redrawn 1,000 times (the same cluster bootstrap, seed 42). For timing, the slowest and fastest are taken month by month along the curve.

- **Where we know least, the range is widest.** If the data and the original assumption disagree, the range covers both. A case type that does not pass Tests 10 or 11 keeps its current middle figure, but its range still shows what the data says.
- **What is shown for each:** present value, borrowing base, available credit, coverage ratio and covenant status, with the loan balance marked against the range.
- **It is not a forecast.** Safe assumes every cell is at its worst end at once, and aggressive the opposite, so the true result should rarely be that extreme. No probability is attached to either end.
- **It is not the Monte Carlo range.** P10 to P90 shows luck if the assumptions are right. This range shows what happens if the assumptions are off.
- A cell with no public data has no range of its own, and the screen says so.

**Which one sets the limit.** Available credit uses the **middle**. The advance rates (30% to 45% of value) are already the lender's safety margin, so lending on the safe case as well would count the same caution twice. The other two guide the decision:

- If a firm's loan balance is above its **safe** borrowing base, the dashboard and PDF show a "watch" notice: the loan depends on the middle assumptions holding.
- The **aggressive** case never sets a limit, and is labeled "for information only".
- A version that raises any firm's middle borrowing base still needs a written reason, and the approval screen shows the safe figure beside it.

The existing caps can interact (see "Known interactions" in `docs/assumptions.md`), so a higher-valued case could in rare cases give a slightly lower counted value. If the three figures are ever out of order for a firm, the screen says so instead of hiding it.

### 3. Where case lengths come from

How long a federal case took is public. The FJC file gives each case's filing and termination dates, which is what the curves are built from: 246,234 of our 417,678 cases have ended, 157,372 are still open and 14,072 moved to another court. What is not public is money: settlement amounts and fees.

The JPML rule stands: its monthly reports only count cases. A possible source between yearly FJC files is CourtListener, a free archive of federal dockets with filing and termination dates. It is not used in this plan, because it holds only the dockets people have contributed, which may not be typical. Adding it needs its own plan, with each case matched to the FJC file by court and docket number so that none is counted twice.

### Order of work

The curves, groups and blend (step 2) use the once-per-cell rule from the start. The safe, middle and aggressive cases are built with the proposal (step 5) and appear in the dashboard and PDF (step 6).

## Addendum 2, 2026-12-16: showing the lending range (written before any recalibration code)

Each firm's page shows the safe, middle and aggressive borrowing bases side by side, always, with the loan balance marked. Below them, a **slider** runs from safe through middle to aggressive and shows the figures at any point between.

- **The slider explores; it never sets the limit.** It opens at the middle, the official limit. At any other position the screen says "what-if only" and still names the official figure. Moving it saves nothing, and the PDF prints the three fixed figures only.
- **It moves the assumptions, not the dollars.** Halfway between safe and middle means recovery chances and curves halfway between the two, and the firm is valued again from those. Averaging the dollar figures would be wrong, because the concentration caps do not move in a straight line.
- **Each position shows** the borrowing base, available credit or shortfall, coverage ratio and covenant status.
- **The API calculates every position** (21 steps, 5 points apart), so the dashboard only displays, as everywhere else in the app.
- The slider has no probability attached: "25" is a quarter of the way from safe to aggressive, not a 25% chance.

Built with the safe, middle and aggressive cases in steps 5 and 6.

## Addendum 3, 2026-12-18: details for step 3 (written before any step 3 code)

No recalibration result has been seen. These settle points the plan left open:

1. **Evidence for recovery.** A cell's *n* for recovery is the effective number of groups among its cases that ended with a known outcome, since only those say anything about recovery. Timing keeps the cell's effective groups over all its cases.
2. **Near-ties.** "Within 1% of the best score" means no more than 1.01 times the best average Brier score. "Never" counts as the largest *k*.
3. **The blend at 12 and 24 months** is Z × the public curve's share ending by then + (1 − Z) × today's stage model's figure, so at Z = 0 it equals today's model exactly.
4. **What is scored.** Test 10 leaves out cases that moved to another court within the window, as the backtest did. Test 11 scores cases that ended within the window.
5. **The comparable-cases engine** is reported only. Where it has no answer, today's stage model's figure is used.
6. **The rehearsal** runs on entirely invented cases, with invented dates as well as endings, so it shows nothing about the real file. The backtest's rehearsal kept real dates, which leaked some real information (see the backtest plan's addendum).

## Addendum 4, 2026-12-20: details for step 5b

**When this was written.** After step 5a's proposal figures were seen (including each cell's share still open where the data ends), and after one trial run of the review on the synthetic demo firms. That run showed Alpha's borrowing base rising by about $32,000 and Bravo's and Charlie's falling. None of these points changes which assumptions the proposal holds. They settle how the review shows them and how a version is approved.

1. **Version numbers.** A version is numbered one after the highest stored so far, not by the database's counter. Postgres never reuses a counter value, so rolled-back test inserts left a gap (the first real proposal was stored as version 8). A proposal nobody has decided can be **withdrawn** (deleted), which frees its number. A decided version is never deleted or changed.
2. **What caused the change.** Four sets of assumptions are valued in order:
   - before;
   - discounting: where a cell gains a curve, its old timing written as a monthly curve, so the timing is the same but the discount is averaged over the months;
   - timing: the new curve with the old recovery chance;
   - after.

   Each step's effect is the difference from the one before, so the three always add up to the total change. If the order changed, the split would change too. This order is fixed here.
3. **Tail warning.** A changed curve is flagged when **25% or more** of its cases are still open where the court data ends. This threshold was chosen after seeing the shares: on the current proposal it flags class action and personal injury settlement talks (31.8% and 39.2%), and any threshold above 19.8%, up to 31.8%, would flag the same two. So for every firm the review also shows the borrowing base with every assumed tail at half speed, with no threshold, so the reader can judge how much leans on the tail.
4. **Covenant status** means the dashboard's level (ok, watch or breach), using the same simulation as the dashboard: 10,000 scenarios, the moderate correlations and seed 42. Before and after use the same draws.
5. **Firms.** Every firm with a facility is reviewed, not only the three demo firms.
6. **Approving.** A name is always required. A written reason is required when any firm's borrowing base rises, by even one cent. The review is worked out again at the moment of approval, from the firms in the database then, so a rise that appeared after the proposal was made still needs a reason. Rejecting needs a name; a reason is optional but stored if given.
7. **Still to come (step 5c):** the safe, middle and aggressive range and the slider positions, as set out in addenda 1 and 2.

## Addendum 5, 2026-12-20: details for step 5c

**When this was written.** After the public data's ends were computed and one trial run of the range on the synthetic demo firms. That run showed Alpha's loan ($1.5M) above its safe borrowing base. Nothing here changes the plan's definitions in addenda 1 and 2. These points settle how they are computed and shown.

1. **The ends.** In each cell, whole groups are redrawn 1,000 times with seed 42, separately for each cell. Each redraw's curve is continued past the data with the same assumed tail as the proposal's curves. Then the 10th and 90th percentiles are taken month by month: the 10th of the share still open is the fast end, and the 90th is the slow end. The redraws reuse each group's endings counted by day. A test checks that drawing every group once gives exactly the cell's own Kaplan–Meier curve and recovery rate. The ends are stored in `validation/output/public_ranges.json`, which the app reads.
2. **Safe and aggressive always use curves.** Where the middle has none (version 1), safe and aggressive are still discounted over the months. Step 5b's "discounting" line shows how small that difference is.
3. **Slider.** Position 50 is the middle version itself, unchanged, so the official figure is never recomputed in a different way. Other positions mix recovery chances (rounded to 4 decimal places) and curves, month by month, between the neighboring ends.
4. **Covenant status at slider positions** leaves out the simulated breach check, so all 21 positions stay quick. The three fixed figures (safe, middle and aggressive) include it, as the dashboard does.
5. **The review** now shows each firm's safe borrowing base with the proposal as the middle, and whether the loan would be above it ("watch").
6. **Until step 6**, the rest of the dashboard still uses version 1 directly, so the range's middle matches it only while version 1 is in force.
7. **What the ends show.** Mass torts have the widest ranges (recovery from about 49% to 97% at settlement talks), because a few large MDLs hold most of their cases. That is the "where we know least, the range is widest" case the plan expected.

## Addendum 6, 2026-12-21: what uses the version in force (step 6a)

- **The version in force:** every firm page (valuation, borrowing base, covenant status, simulation, concentration, aging), the MDL tracker's firm exposure, the firm PDF, the lending range's middle, and the Compare form's model figures. The PDF prints the version in its footer, on the right. When a version has a curve for a stage, the Compare form draws that curve instead of the lognormal.
- **Version 1 on purpose:**
  - The command-line reports that regenerate committed documents (`borrowing_report`, `value_report`, `simulation_report`, `convergence_report`, `exact_covenant_report`), so those documents stay reproducible.
  - The Public data analysis, which compares the original assumptions with the court data. Step 6b labels it as version 1.
- While version 1 is in force, every figure is unchanged to the cent; a test checks this for every firm.
