# What-if screening

A lender deciding whether to fund a new case asks one question: **if we fund this, what happens to the loan?** Screening answers it without saving anything. You enter a prospective case and, optionally, how much would be lent against it. The app runs the same rules as every firm page twice: once on the portfolio as it stands, and once with the case added.

`POST /firms/{id}/screen` (engine: `api/engine/screening.py`). On the dashboard: the **What if** sub-tab on each firm page (`web/src/components/ScreenTab.tsx`).

> **Decision support, not a prediction, and not legal advice.** The figures apply this project's illustrative assumptions (the assumption version in force) to the case as entered.

## What you enter

| Field | Meaning |
|---|---|
| case type, stage, filing date, state | As for any case. |
| projected fee | The whole contingency fee if the case recovers, before any split. |
| fee share | The firm's share after referral or co-counsel splits (default 1). |
| MDL docket | For a mass tort in an MDL. Its common-benefit share is applied like the firm's own MDL cases (20% unless an assessment is on file). |
| advance | Money the lender would lend against the case. It is added to the loan balance (default $0). |

The case also gets the firm's **loan maturity**, so only value expected before the loan is due counts.

## What comes back

- **The case on its own:** win chance and expected years (from the model in force), net fee, expected fee, present value, and the value range: $0 if it loses, or its present value divided by its win chance if it recovers. Each case either recovers or it doesn't, so that pair is the honest range for one case.
- **The loan before and after:** present value, counted value (after the caps), borrowing base, loan balance, available credit, how far the loan is over the borrowing base, coverage ratio, cushion, covenant status (the dashboard's four checks) and the simulated breach chance (10,000 futures, the alert settings).
- **What it adds:** the change in counted value and in the borrowing base.
- **Concentration shares** the case touches, before and after, with each cap: the case itself against the single-case cap, its case type, its state, and its MDL.
- **Flags:** plain sentences on what to look at. For example: the caps cut the case, it pushes a share over a cap, the advance is more than the commitment has left, the loan is or stays over the borrowing base, covenant status gets worse or better.

## Two design points

**The same futures.** The simulation draws each case's luck in list order, and the new case is added at the end. So every existing case gets exactly the same 10,000 futures in both runs. Any change in the breach chance comes from the new case, not from fresh random draws. This trick is called *common random numbers*, and a test proves it: a case worth $0 leaves the breach chance exactly unchanged.

**A case can add more than it is worth.** The caps are shares of the total. Adding value raises the total, which raises every cap, so cases that were being cut back can count for more. Screened against Alpha, a $150,000 personal injury case worth $124,172 adds $167,632 of counted value: New York and California were over the 25% state cap, and the bigger total loosened it. The reverse happens too: a $2M class action worth $592,284 adds only $207,299, because on its own it is 15.5% of Alpha's portfolio, over the 10% single-case cap.

## Examples (as of 2026-12-27, version 1)

| Firm | Case | Advance | Borrowing base | Breach chance | What the flags say |
|---|---|---|---|---|---|
| Alpha | PI, settlement talks, NY, $150k fee | $50,000 | $1,004,483 → $1,076,042 | 19.7% → 18.1% | Adds more than it is worth (caps loosen); the loan stays over the base, $47,958 instead of $69,517 |
| Alpha | Class action, discovery, CA, $2M fee | $0 | $1,004,483 → $1,071,016 | 19.7% → 14.0% | The caps count only $207,299 of $592,284; over the single-case cap; the loan is $2,984 over |
| Bravo | PI, settlement talks, NY, $150k fee | $0 | $1,189,306 → $1,249,480 | 83.2% → 78.1% | The loan stays $840,520 over the base: one case can't fix a maturity mismatch |
| Charlie | Class action, discovery, CA, $2M fee | $300,000 | $6,815,244 → $7,254,098 | 0.72% → 1.17% | Adds more than it is worth; status stays ok, though the breach chance rises with the advance |

## Limits

- One case at a time. A batch of new cases can be screened by adding them to a test firm.
- The case's value comes from the same stage table as every case. Nothing about this case's facts (its judge, its evidence) is known to the model; that is what the Compare form's public comparables are for.
- Screening doesn't change the facility's terms: same commitment, advance rates and caps.
