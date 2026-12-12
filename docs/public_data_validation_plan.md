# Public-data validation: plan (written before any comparison)

This plan is committed before the comparison script exists, so the tests and their pass marks cannot be tuned to the results. The results go in a separate file, `docs/public_data_validation.md`, written by `validation/compare_assumptions.py`.

## What is compared

The model's assumptions for a case at the **filed** stage (`docs/assumptions.md`) against federal cases in the FJC Integrated Database. Only the filed stage is compared: the IDB records a filing date but not when a case reached discovery or settlement talks.

| Model case type | Public group (IDB) |
|---|---|
| `pi` (personal injury) | Personal-injury nature of suit (310, 320, 330, 340, 350, 360, 362), not in an MDL, not a class action |
| `mass_tort` | Product-liability nature of suit (195, 245, 315, 345, 355, 365, 367, 368, 385), in an MDL (ORIGIN 6 or 13, or an MDL docket number) |
| `class_action` | Filed as a class action (CLASSACT = 1), not in an MDL, any nature of suit |

All groups use the same case types as Table C-5 (prisoner petitions and the other excluded types are left out).

## Test 1: time to resolution

**Model side.** Resolution time is lognormal with the table's mean and spread σ = 0.5 (`api/engine/simulation.py`), so its median is mean × e^(−σ²/2) = 0.8825 × mean:

| Model type | Mean years | Median months | Share still open after 3 years |
|---|---|---|---|
| `pi` | 2.0 | 21.2 | 14.4% |
| `class_action` | 4.0 | 42.4 | 62.8% |
| `mass_tort` | 5.0 | 52.9 | 78.0% |

**Public side.** Cases that *ended* in a given year make durations look short, because the slow cases are still open and left out. Instead, follow every case **filed** from October 1, 2021 (the start of fiscal 2022) onward. The five-year file holds all of them: each either ended by September 30, 2026 or is listed as pending on that date. Cases still open are counted as "at least this long" (censored); so are cases closed by a transfer or remand (DISP 0, 1, 10, 11), because they did not resolve in that court but moved to another one (for example into an MDL), and counting the move as a resolution would make them look weeks long. The share still open at each age is then estimated, with the **Kaplan–Meier** method, the standard way to measure durations when some cases have not finished yet. This gives a median time to resolution and the share still open after 3 years for each group.

If fewer than half of a group's cases have ended within the window, the median cannot be measured. It is then reported as "longer than the longest follow-up", and the median test counts as a pass only if the model's median is also beyond that point.

**Pass marks:**
- Median: the model's median is within ±50% of the public median (between 0.5× and 1.5×).
- Three years: the model's share still open after 3 years is within ±15 percentage points of the public estimate.

## Test 2: chance of recovery

**Model side.** Probability of a recovery at filing: `pi` 0.65, `class_action` 0.45, `mass_tort` 0.55.

**Public side.** The IDB does not record who was paid, so the public figure is a range from terminated cases in the same groups (filed from fiscal 2022 onward, ended by September 30, 2026), leaving out cases that were transferred or remanded, because they end somewhere else:
- **Lower bound**: settled (DISP 13), consent judgment (DISP 5), or a judgment for the plaintiff (JUDGMENT 1 or 3).
- **Upper bound**: the lower bound plus voluntary dismissals (DISP 12), which often follow a private settlement but can also mean the plaintiff gave up.

**Pass mark:** the model's probability lies inside the public range, widened by 5 percentage points on each side.

## How results will be read

- A pass means the assumption is in a plausible range for federal cases. It does not mean the assumption is right for a funded portfolio.
- Every miss is written up with its size and direction. No assumption is changed in this step: changing `docs/assumptions.md` is a separate decision.
- **Selection bias**: public data covers every case. A lender funds only cases it judged strong, so funded cases should recover more often than the public range suggests, and may also resolve at a different speed.
- **Federal only**: state-court personal-injury and mass-tort cases are not in the IDB.
- **Short window**: the cohort is followed for at most five years. A long-tailed group (mass torts in particular) can have most of its cases still open, so its median may not be measurable.
- **Cohort mix**: one large MDL can dominate the mass-tort group. The results report the largest MDLs' share of the group.
