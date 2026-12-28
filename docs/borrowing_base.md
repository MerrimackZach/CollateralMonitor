# Borrowing base results

How the borrowing base rules in [borrowing_base_plan.md](borrowing_base_plan.md) change the demo firms, step by step. Every figure here is under assumptions version 1, moderate correlation, 10,000 simulated futures and seed 42, as the tests use.

## Step 2: net fees (2026-12-27)

A case now counts at the firm's net fee: the projected fee × the firm's share × (1 − 20% for cases in an MDL).

### Where the borrowing base falls

| Firm | Before | Shares only | Assessments only | After |
|---|---:|---:|---:|---:|
| Alpha | $1,724,874 | $1,263,929 | $1,688,612 | $1,234,489 (−28.4%) |
| Bravo | $2,861,249 | $2,138,031 | $2,643,007 | $1,993,346 (−30.3%) |
| Charlie | $11,495,204 | $8,078,147 | $11,364,549 | $7,944,176 (−30.9%) |

- **Referral and co-counsel shares do almost all of it.** The 40% class-action share hits each firm's largest cases.
- **MDL assessments cost 1% to 8%.** Mass torts already count little after the caps and their 30% advance rate.
- **About 30% of the collateral was a fee the firm would never keep.** This is the kind of overstatement a lender's field exam exists to catch.

### The resized loans and where each firm stands

Each loan was resized by the rule in the plan's addendum 1.

| Firm | Loan before → after | Borrowing base | Available credit | Coverage | Status | Breach chance |
|---|---|---:|---:|---:|---|---:|
| Alpha | $1,500,000 → $1,074,000 | $1,234,489 | $160,489 | 2.88x | ok | 3.3% |
| Bravo | $3,000,000 → $2,090,000 | $1,993,346 | $0 (over by $96,654) | 2.59x | breach | 3.2% |
| Charlie | $8,000,000 → $5,529,000 | $7,944,176 | $2,415,176 | 3.51x | ok | 0.08% |

Before net fees, the statuses were watch, breach and ok, with breach chances of 6.8%, 4.9% and 0.6%. The resized loans keep each firm's loan the same share of its borrowing base, so Bravo is still over its base. Alpha's breach chance falls even though its coverage is a little lower (2.88x against 2.99x): its class actions, which win or lose all at once, made up 68% of its value before and 48% after, so its outcomes are less lumpy.

## Step 3: the 25% MDL cap (2026-12-27)

No single MDL may count for more than 25% of a firm's total value. Every case in an MDL over the cap is reduced by the same percentage, right after the per-state cap, in the borrowing base and inside every simulated future. Each facility stores the limit as `per_mdl`, so a lender can change it.

**It does not bind for any demo firm,** so every figure above is unchanged. After net fees, each firm's mass torts are spread across seven MDLs and each counts for little. The largest single MDL is 1.8% of Alpha's value (MDL 3094), 6.6% of Bravo's (MDL 2873) and 1.2% of Charlie's (MDL 2738). The cap is a safeguard for a portfolio concentrated in one MDL; the tests check that it works on one.
