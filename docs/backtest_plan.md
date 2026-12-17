# Backtest: plan (written before any prediction is made or scored)

A **backtest** asks: if we had used this model on an earlier date, knowing only what was known then, how well would it have predicted what happened next? This plan is committed before any backtest code exists, so the method, scores and pass marks cannot be tuned to the results. Results go in `docs/backtest.md`, written by `validation/backtest.py`. Tests are numbered on from `docs/public_data_validation_plan_2.md`, which ended at Test 6.

## What was already known when this was written

- **Sample sizes only.** To choose the dates, the public case file was used to count how many cases were open on each candidate date, by case type, age and MDL. No prediction was made, and nothing about how those cases later ended was looked at.
- **Earlier results.** Tests 1 to 5 already showed that the model is slower than federal cases and that its timing spread is too narrow. The stage model is therefore **expected to miss** the timing tests below. The open questions are by how much, whether its recovery chances hold up case by case, and whether the comparable-cases engine does better than a simple average.

## Data

`validation/output/public_cases.csv.gz`: 417,678 federal cases filed from 2021-10-01, followed to 2026-09-30, in the groups `pi`, `class_action` and `mass_tort` defined in part 1. It is committed, so anyone with the repository can rerun the backtest.

## Freeze dates and horizons

A **freeze date** is the day we pretend it is. A **horizon** is how far ahead we predict. Every horizon ends on or before 2026-09-30, so each outcome had time to happen. Counting cases that simply had not had time to end as "did not end" would bias the scores; this avoids it.

| Freeze date | Horizon | Outcome window ends | Role | Cases to score | `mass_tort` / `pi` / `class_action` |
|---|---|---|---|---|---|
| 2024-09-30 | 12 months | 2025-09-30 | **headline** | 122,851 | 93,872 / 21,901 / 7,078 |
| 2024-09-30 | 24 months | 2026-09-30 | **headline** | 52,492 | 33,088 / 14,339 / 5,065 |
| 2023-09-30 | 12 months | 2024-09-30 | repeat | 102,870 | 81,650 / 16,050 / 5,170 |
| 2025-09-30 | 12 months | 2026-09-30 | repeat | 123,746 | 89,165 / 25,829 / 8,752 |

The case counts are before leaving out transfers (see "Cases that moved to another court").

**Why 2024-09-30 is the headline, not 2023-09-30.** The file starts with cases filed in October 2021, so on 2023-09-30 it held under 24 months of history. Nobody could have measured from it how often cases end within 24 months. 2024-09-30 is the only date of the three with both enough history to learn a 24-month figure and 24 months of outcomes to score it.

**Which cases are scored.** Cases open on the freeze date (filed on or before it, not yet ended or transferred) whose age plus the horizon fits inside the history available that day. In practice: filed on or after 2022-10-02 for 12 months, and on or after 2023-10-02 for 24 months. Older open cases are left out because the history has no example of a case that old being followed long enough.

**What this covers.** Age stands in for stage, as in Test 5: under 12 months is `filed`, 12 to under 24 is `discovery`, 24 or more is `settlement_talks`.

| Freeze date, horizon | `filed` | `discovery` | `settlement_talks` |
|---|---|---|---|
| 2024-09-30, 12 months | 52,789 | 70,062 | 0 |
| 2024-09-30, 24 months | 52,492 | 0 | 0 |
| 2023-09-30, 12 months | 102,870 | 0 | 0 |
| 2025-09-30, 12 months | 59,289 | 29,823 | 34,634 |

So the 24-month test only judges the `filed` assumptions, and `settlement_talks` is only judged by the 2025-09-30 repeat.

## What was known on the freeze date

Every case is cut back to the freeze date before any predictor sees it:

- cases filed after the freeze date are removed;
- cases that ended later are shown as still open, with their follow-up stopping on the freeze date;
- their outcome and recovery fields are blanked.

**Leak test.** Randomly changing everything that happened after the freeze date must leave every prediction exactly the same. This runs as an automated test.

**Leaks that cannot be removed.** The file holds each case's nature of suit, MDL number and class-action flag as last recorded, not as of the freeze date. A case that joined an MDL later already shows that MDL. This affects how cases are grouped for every predictor, and could slightly favor the comparable-cases engine. Also, the engine's matching rules were designed in December 2026 by people who had seen this file's overall results.

## The three predictors

| Predictor | Chance of ending within the horizon | Chance of recovery |
|---|---|---|
| **Stage model** (`LookupTransitionModel`) | from its lognormal timing for the case's type and stage (mean from the table, σ = 0.5), starting on the freeze date | the table's probability for the type and stage |
| **Benchmark** (one average for every case) | look back one horizon: of all cases open then, the share that ended by the freeze date | of those that ended in that look-back window, the share that recovered |
| **Comparable-cases engine** (`engine/comparables.py`) | its Kaplan–Meier figure from the case's age, using matches from the frozen data | its recovery share among matches that ended after that age |

The benchmark gives every case in a test the same number, whatever its type. For example, for 12 months from 2024-09-30 it takes the cases open on 2023-09-30 and asks what share had ended by 2024-09-30. It uses only the past and asks the same question as the test.

The stage model's timing figures are already fixed by its assumptions (no public data is involved):

| Case type | Stage | Ends within 12 months | Ends within 24 months | Recovery |
|---|---|---|---|---|
| `mass_tort` | `filed` | 0.1% | 5.7% | 55% |
| `mass_tort` | `discovery` | 1.2% | 19.2% | 65% |
| `mass_tort` | `settlement_talks` | 28.7% | 79.5% | 80% |
| `class_action` | `filed` | 0.6% | 12.8% | 45% |
| `class_action` | `discovery` | 5.7% | 42.2% | 60% |
| `class_action` | `settlement_talks` | 59.9% | 94.9% | 75% |
| `pi` | `filed` | 12.8% | 59.9% | 65% |
| `pi` | `discovery` | 45.4% | 89.8% | 75% |
| `pi` | `settlement_talks` | 94.9% | 99.9% | 88% |

**When the engine has no answer.** It returns nothing when its matches were not followed long enough, for example in a young MDL. The benchmark's number is used for those cases, so all three predictors are scored on the same cases. The share filled in is reported, and the engine is also scored on only the cases it answered. If it answered fewer than half, its result is marked "limited coverage".

**Also shown, with no pass mark:** one average *per case type*, computed the same way as the benchmark. It is a harder benchmark, and shows whether a predictor knows more than the case type alone.

## Outcomes

- **Ended:** `resolved` = 1 with an end date after the freeze date and on or before the window's last day.
- **Recovery:** the `recovered` field (Test 6's narrow estimate: settled, consent judgment, judgment for the plaintiff, or a voluntary dismissal more than 180 days after filing). It is a stand-in, because the data does not record who was paid.

Recovery is scored only among cases that **ended within the window**, because an open case has no outcome yet. This is fair to the stage model, which treats timing and outcome as independent: its recovery chance is the same however soon a case ends. It does mean the test says nothing about cases that take longer.

**Cases that moved to another court** within the window (transfers and remands) have an unknown outcome and are left out, from the scores and from the benchmark's look-back alike. Their number is reported. The engine treats them as "at least this long", as it does today.

## Scores

- **Brier score:** the average of (predicted chance − what happened)², where what happened is 1 or 0. It runs from 0 (perfect) to 1 (always certain and wrong); lower is better. Predicting 50% for everything scores 0.25.
- **Brier skill:** 1 − (predictor's Brier ÷ benchmark's Brier). Above 0 beats the benchmark, 0 ties it, below 0 is worse.
- **Calibration:** of the cases given about a 30% chance, did about 30% happen? Predictions go into ten equal bins (0 to 10%, 10 to 20%, and so on). The **calibration gap** is the average distance between predicted and actual across bins, weighted by the number of cases in each. The chart shows predicted against actual, with each bin's case count.
- **Log loss:** like the Brier score, but much harsher on confident mistakes. Predictions are limited to 0.1% to 99.9%, because one certain mistake would otherwise make it infinite. Reported, no pass mark.

**95% ranges.** Cases in the same MDL tend to end together, so treating 93,872 mass torts as independent would make the ranges far too narrow. The ranges come from a **cluster bootstrap**: redraw whole groups of cases at random with replacement, rescore, repeat 2,000 times (seed 42) and take the middle 95%. A group is an MDL, or the court for a case with no MDL number. Each redraw scores every predictor on the same cases, so the range on the *difference* from the benchmark is a fair comparison. The ranges do not cover uncertainty in the benchmark's average itself.

## The tests and pass marks

| Test | Question | Headline setting |
|---|---|---|
| **Test 7** | Does the case end within 12 months? | 2024-09-30, 12 months |
| **Test 8** | Does the case end within 24 months? | 2024-09-30, 24 months |
| **Test 9** | Does a case that ends do so with a recovery? | 2024-09-30, ended within 24 months |

Tests 7 and 9 are repeated at 12 months from 2023-09-30 and 2025-09-30.

The stage model and the engine are each judged on two marks per test:

1. **Beats the benchmark.** *Pass:* lower Brier score, and the 95% range of the difference is entirely below zero. *Tie:* the range includes zero. *Miss:* the range is entirely above zero.
2. **Calibrated.** *Pass:* calibration gap of 10 percentage points or less, the same tolerance as Tests 3 and 6.

Both marks are given for all cases together and for each case type. All cases together is the headline, but 63% to 79% of its cases are mass torts, depending on the setting, so the write-up may not say a predictor "beats the benchmark" without naming any case type where it does not.

If a repeat date gives a different verdict on mark 1, the write-up calls the result "not stable over time".

## Sensitivity checks (reported beside the headline, never replacing it)

1. **Transfers:** count every left-out transfer as "did not end", then as "ended" (Tests 7 and 8).
2. **Paper closures:** leave out stays and statistical closings (`paper_closure` = 1), the issue found in part 2, from the scores and the look-back, and have the engine treat them as still open.
3. **Largest MDL:** leave out the mass-tort MDL with the most cases being scored. On 2024-09-30 that is 3M earplugs (2885), 42% of the mass torts in the 12-month test and 29% in the 24-month test.
4. **Ended in a recovery within the window:** one yes/no outcome for every case, predicted as (chance of ending) × (chance of recovery). Unlike Test 9, it does not depend on which cases happened to end.

If a check changes a headline verdict, the write-up marks that verdict "not robust".

## Order of work

1. Commit this plan.
2. Write the scoring functions and test them on small hand-made data first. Example: predictions 0.8, 0.3 and 0.6 with outcomes 1, 0 and 0 give a Brier score of (0.04 + 0.09 + 0.36) ÷ 3 = 0.1633.
3. Write the freeze step and the predictors, with the leak test. Scoring calls the engine's method in a faster batched form, which must match `find_comparables` and `project` exactly on a random sample of 500 cases per setting, or the run stops.
4. Run `validation/backtest.py` once on the real file and write up whatever it shows.

**Outputs:** `validation/output/backtest_scores.csv`, `backtest_calibration.csv` and `backtest_coverage.csv` (cases scored, left out and filled in); `docs/backtest.md` with charts in `docs/images/`.

If a bug is found after the real run, the fix and the before-and-after results are recorded in a dated addendum. Pass marks and rules do not change.

## How results will be read

- A pass means the predictor was useful on federal cases in these years, not that it is right for a funded portfolio. **Public cases are not funder-vetted cases:** a lender funds cases it judged strong, so funded cases should recover more often and may take a different time to end.
- Age stands in for stage, so a miss can come from the stage model or from that stand-in.
- Federal courts only, cases filed from October 2021, three freeze dates that share many of the same cases. The repeats are a check, not independent proof.
- Every miss is written up with its size and direction. **No assumption changes in this step.**
- Case features are added only later, under their own plan, and only if they beat the benchmark.
- Recalibration gets its own plan. Its credibility constant *k* will be chosen on the 12-month results from 2023-09-30 and 2024-09-30, whose outcomes all fall by 2025-09-30, and checked on the 2025-09-30 freeze date, so it is not judged on the outcomes that chose it.

## Addendum, 2026-12-16 (written after the code was rehearsed, before the real run)

**Details settled before the real run.** The plan left three points open:

- The "largest MDL" check leaves that MDL out of the cases being scored, not out of the benchmark's look-back or the engine's matches.
- The "ended in a recovery" check uses the 24-month headline setting and is compared with Test 9's verdicts.
- "Not robust" and "not stable over time" are judged on all cases together. Every score by case type is still in the results file.

**Something was seen early.** The scoring script was rehearsed on the full file with made-up outcomes after each freeze date, but with real history before it. The rehearsal's write-up therefore showed the real predictions, including the benchmark's averages. Those overlap the tests: the share of cases that ended in the year to 2024-09-30 (32.9%) is close to what Test 7's 2023 repeat scores, and the share in the year to 2025-09-30 (48.3%, with 90.2% of those recovering) is close to what Test 7's headline scores and bears on Test 9. So the size of the stage model's likely timing miss was partly visible before the real run. No score against a real outcome was computed.

The three details above were already in the code before that rehearsal ran. No method, score, pass mark or check changed because of what it showed. The rehearsal now gives every case a made-up ending, so it no longer reveals anything.
