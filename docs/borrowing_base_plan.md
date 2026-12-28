# Plan: making the borrowing base more accurate

Written 2026-12-23, before any firm's figures were worked out under these rules. Later changes go in dated addenda at the end, as in the recalibration plan. The numbers chosen here are not to be tuned after seeing their effect.

## Why

Today a case counts at its projected fee × win chance × discount for time, capped at 10% per case, 60% per case type and 25% per state, then multiplied by its type's advance rate. That overstates the collateral in two ways a litigation lender would catch at once:

1. **The fee isn't all the firm's.** A firm often shares the fee with a referring or co-counsel firm. In an MDL, the judge also takes a common-benefit assessment for the lawyers who led the litigation, and that assessment comes out of the private attorney's fee, not the client's share ([Stryker MDL order](https://www.mad.uscourts.gov/caseinfo/pdf/mdl/2768/Order%2013.pdf)).
2. **The loan and the cases run on different clocks.** A case expected to pay after the loan matures can't repay it. Today there is no maturity date at all.

The stress tests add a third: cases in one MDL win or lose together, but no cap limits how much of the collateral one MDL can be.

## The rules

### 1. Net fee

The firm's net fee = projected fee × the firm's share × (1 − the common-benefit share, for cases in an MDL).

- **Projected fee** means the whole contingency fee on the case, before any split. That is what the field already holds; `docs/assumptions.md` will say so.
- **The firm's share** is a new field on each case: 1.00 when the firm keeps the whole fee.
- **The common-benefit share** is a new field on each MDL, as a share of the *fee*. Orders set it as a percentage of the client's gross recovery, and the fee is itself a percentage of that recovery, so the share of the fee = assessment ÷ contingency rate. The default is an 8% fee assessment on a 40% mass tort contingency fee: 8% ÷ 40% = **20% of the fee**. Real orders range from about 4% ([Stryker](https://www.mad.uscourts.gov/caseinfo/pdf/mdl/2768/Order%2013.pdf)) to a 12% request ([Xarelto](https://www.laed.uscourts.gov/sites/default/files/xarelto/Order%20Awarding%20Attorneys%20Fees.pdf)), with 6% to 9% common ([Gadolinium, opioids](https://images.law.com/contrib/content/uploads/documents/292/62434/Opioid-Contingency-Fees-holdback-proposal-1.pdf); [Ethicon Physiomesh](https://www.gand.uscourts.gov/sites/gand/files/rws2782_Doc662.pdf)). The default can be replaced per MDL once its own order is known.

**The demo firms' shares**, filled in once by a migration with a fixed seed, so every machine gets the same values:

| Case type | Firm keeps the whole fee | Otherwise | Why |
|---|---|---|---|
| Personal injury | 70% of cases | 2/3 of the fee | The classic referral fee is one third of the fee ([Minnesota Lawyers Professional Responsibility Board](https://lprb.mncourts.gov/articles/Articles/New%20Focus%20on%20Referral%20Fees.pdf)). |
| Mass tort | 50% of cases | 1/2 of the fee | Mass torts are often run with co-counsel splitting the fee. |
| Class action | none | 40% of the fee | Class fees are awarded to all class counsel and shared among them. |

### 2. Maturity

Each facility gets a maturity date. A case counts only for the part of its value expected to arrive **by** maturity: its timing curve is cut off at the maturity month, so the chance it resolves later counts for nothing. For a case with no curve, today's lognormal timing is used as a curve, as in recalibration step 5.

Demo maturities: Alpha 2029-06-30, Bravo 2028-12-31, Charlie 2029-12-31.

### 3. MDL concentration cap

No single MDL may make up more than **25%** of the total value counted, the same share as the per-state cap. The excess counts for nothing, as with the other caps. It is stored with the other limits in each facility's settings, so a lender can change it.

### Order of application

Net fee → value with the maturity cut-off → eligibility and every cap, including the MDL cap → advance rates. The simulation and stress tests use the same rules.

### Deferred: stale cases

Lenders usually stop counting a case that hasn't been updated recently. The app records no update dates yet, so this waits for the CSV import (Track C), which brings them.

## How it will be checked

- **With the new fields left at their defaults** (share 1.00, no MDL assessment, no maturity, no MDL cap), every figure is unchanged to the cent, checked for every firm, as in recalibration step 4.
- **Each rule's step shows every firm's borrowing base before and after**, with the change split by rule, in its write-up.
- **Tests and documents that state exact figures** are updated in the same commit as the change, with the old and new figures recorded.

## Steps

1. This plan.
2. Net fee: new fields, the migration, the engine, tests and the before-and-after.
3. MDL cap.
4. Maturity.

## Addendum 1, 2026-12-27: the demo loans are resized (step 2b)

**When this was written.** After net fees were worked out for the demo firms, and that result seen. The rules and numbers above are unchanged.

**What was seen.** Counting net fees lowers each demo firm's borrowing base by about 30% (Alpha $1.72M to $1.23M, Bravo $2.86M to $1.99M, Charlie $11.50M to $7.94M, under version 1). Almost all of it comes from referral and co-counsel shares; MDL assessments cost 1% to 8%. Every demo loan would then be above its borrowing base.

**What changes.** The demo loans were sized when collateral was counted at the whole fee. A lender values collateral at the firm's net share from the start, so the loans are resized as it would have sized them: **each loan is multiplied by its borrowing base after ÷ before (version 1), rounded to the nearest $1,000**. Alpha $1,500,000 becomes $1,074,000, Bravo $3,000,000 becomes $2,090,000, and Charlie $8,000,000 becomes $5,529,000. Commitments are unchanged.

**Why this is disclosed.** These are demo inputs changed after seeing a result. They follow a rule stated here rather than chosen figures, and the result itself, about 30% less collateral, is recorded in `docs/borrowing_base.md`. A migration resizes a loan only if it still holds its original amount.

**Tests whose story changed.** Alpha no longer warns at the dashboard's moderate correlation: its exact breach figure is 3.3%. It still crosses 5% only once the caps are applied, but now only at high correlation (0.5% before caps, 5.1% after), so the test checks it there. No demo firm now sits just under 5% with a range reaching it, so the PDF's wording for that case is tested on Bravo's report with the figures it had before net fees.
