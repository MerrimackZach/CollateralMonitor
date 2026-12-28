# Synthetic firm study: plan

Written 2026-12-27, before any study firm was generated or run. The results go in `docs/firm_study.md`; any change to this plan after that gets a dated addendum at the end.

## The question

Three demo firms make good stories but poor evidence. Do the patterns hold across many portfolios? Which features of a firm (its size, case mix, concentration, timing, how much of its borrowing base is drawn) drive its **P10**, its **shortfall chance** and its **covenant breach chance**?

## The firms

**300 firms**, numbered 0 to 299. Firm *i* draws its features from `random.Random(f"firm-study:{i}")`, so every machine builds exactly the same firms. None are saved to the database; the study runs on the engine alone, so the dashboard's firms are untouched.

| Feature | How it is drawn |
|---|---|
| Number of cases | Log-uniform from 20 to 600 (many small firms, a few large ones) |
| Class actions | None for 30% of firms; otherwise 1 to 10, evenly |
| Mass torts vs personal injury | The other cases split by a share drawn evenly from 0 to 1 |
| Home-state concentration | Home state = the firm's number mod 8 in the generator's state list. Each case is in the home state with a chance drawn evenly from 12.5% to 80%; otherwise it gets one of the 8 states at random |
| Loan maturity | Evenly from 18 to 48 months after 2026-12-27 |
| Utilization | Evenly from 60% to 100% of today's borrowing base is lent |

Everything else follows the demo firms exactly: cases from the same generator (`app/synthetic.py`, seed 10,000 + *i*), fee shares from the same table (`fee_shares`, under the name "Study Firm *i*"), the 20% common-benefit share for MDL cases, the demo advance rates and caps, a 1.50 minimum coverage ratio, and the commitment set at the loan ÷ 0.7, rounded to $1,000. The loan is the utilization × today's borrowing base, rounded to $1,000. So every firm starts inside its borrowing base, and risk comes from the portfolio, not from an arbitrary loan size.

**Model:** assumption version 1 (the lookup table), so the study needs no database and every figure can be pinned by a test.

## What is measured for each firm

**Features**, worked out from the firm as built: number of cases; the shares of present value in class actions, mass torts and personal injury; the largest case's share; the largest state's share; the largest MDL's share; months to maturity; utilization; and the value-weighted expected years to resolution.

**Results**, from 10,000 futures, seed 42, the alert correlations: present value, borrowing base, loan, coverage ratio, P10 ÷ loan, shortfall chance, exact breach chance with its 95% range, whether the alert would warn (upper end of the range at 5% or more), and the exact breach chance with assumption ranges (κ = 10, σ = 0.5).

## The analysis

1. **One feature at a time:** the **Spearman rank correlation** of each feature with each result, with a 95% range from 2,000 bootstrap resamples of the firms. Spearman uses ranks, so one extreme firm can't dominate it.
2. **All features together:** a linear regression of each result on the standardized features (each rescaled to mean 0, standard deviation 1, so the coefficients compare). A coefficient says how much the result moves for a one-standard-deviation change in that feature, *holding the others fixed*. 95% ranges come from the same bootstrap.
3. **Assumption ranges across firms:** how often ranges raise the breach chance, the median change, and whether the change depends on where the firm started (the pull toward 50% seen for Bravo).

**What counts as a finding:** a feature drives a result if its regression coefficient's 95% range excludes zero. Features whose single-feature correlation is strong but whose regression coefficient is not are reported as "explained by other features".

**Expected, written down now so the result can surprise:** class-action share and the largest case's share raise breach risk; shorter maturity raises it; higher utilization raises it; size lowers it (more cases, more averaging).

## Outputs

- `python -m app.firm_study` writes `docs/firm_study/firms.csv` (one row per firm: features and results) and `docs/firm_study/analysis.csv`, and prints the runtime.
- The results write-up, and charts in the model study PDF together with the assumption ranges.

## Limits

- The generator's stage mix, fee ranges and timing are the demo firms' own; the study shows what those assumptions imply across many portfolios, not what real firms look like.
- Every firm starts inside its borrowing base by construction. Firms that are already in trouble on day one (Alpha, Bravo) come from loan sizing, which the study controls through utilization.
- 300 firms is enough for the main effects, not for small interactions.

## Addendum 1 (2026-12-27, written before the analysis was first run)

- **Case count enters the regression as its log.** Firm sizes run from 20 to 600 and are drawn on a log scale, so the log is the natural unit: "twice as many cases", not "50 more cases". Spearman is unaffected (ranks are the same either way).
- **Personal injury's share is left out of the regression.** The three type shares add up to 1, so a regression can't tell them apart; with class actions and mass torts in, personal injury is what is left.
- **The plan's analysis point 3 is run as a fourth result,** "ranges change" (breach chance with ranges minus without), with the same correlations and regression, plus a summary of how many firms go up or down.
