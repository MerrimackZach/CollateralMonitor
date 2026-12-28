# Assumption ranges: results

The plan, written first: [assumption_ranges_plan.md](assumption_ranges_plan.md). Settings κ = 10 (win chances) and σ = 0.5 (durations), shared within each case type × stage cell. Every figure is from 10,000 futures, seed 42, the alert correlations (mass torts 0.30, class actions 0.20), loan maturity on, as of 2026-12-27, under assumption version 1 (see addendum 1 in the plan).

## Table values against ranges

| Firm | Run | Mean | P10 | P90 | Shortfall | Exact breach chance (95% range) |
|---|---|---|---|---|---|---|
| Alpha | Table values | $3,247,292 | $1,899,695 | $4,946,544 | 0.10% | **19.7%** (19.0 to 20.5) |
| | With ranges | $3,396,689 | $1,823,084 | $5,308,405 | 0.59% | **21.7%** (20.9 to 22.5) |
| | Ranges, each case its own | $3,375,433 | $1,926,830 | $5,138,214 | 0.07% | 16.8% (16.1 to 17.6) |
| Bravo | Table values | $3,319,886 | $2,216,308 | $5,202,231 | 5.8% | **83.2%** (82.5 to 83.9) |
| | With ranges | $3,846,220 | $2,235,853 | $5,867,149 | 6.3% | **57.0%** (56.1 to 58.0) |
| | Ranges, each case its own | $3,837,267 | $2,494,225 | $5,721,970 | 2.0% | 55.8% (54.8 to 56.8) |
| Charlie | Table values | $17,821,454 | $14,058,420 | $21,790,319 | 0% | **0.72%** (0.57 to 0.91) |
| | With ranges | $17,982,337 | $13,316,530 | $22,834,438 | 0% | **1.84%** (1.59 to 2.12) |
| | Ranges, each case its own | $17,974,899 | $14,088,351 | $22,061,760 | 0% | 0.57% (0.44 to 0.74) |

## What it shows

**1. Ranges widen every firm's outcomes.** The gap from P10 to P90 grows by 14% for Alpha, 22% for Bravo and 23% for Charlie. Not knowing the true assumptions is a real risk on top of each case's own luck.

**2. Shared errors are what matter.** When each case draws its own win chance, the errors mostly cancel and the breach chance barely moves, or even falls (Alpha 16.8%, Charlie 0.57%). When one error hits every case in a cell, as it would if the table were wrong, Alpha rises to 21.7% and Charlie's breach chance is two and a half times its table-value figure. For Alpha and Charlie the shared and per-case figures are further apart than their 95% ranges, so this is systematic risk, not noise. For Bravo the two are within their ranges.

**3. Uncertainty can make a bad position look less certain, not better.** Bravo's breach chance *falls* from 83% to 57%. With table values, most of Bravo's value lands just after its loan matures, so most futures breach. A range on timing means some futures resolve faster and land inside maturity. When a firm is already likely to breach, widening the outcomes pulls the probability toward 50%. When it is unlikely to (Alpha, Charlie), widening pushes it up. Both are the same effect: the extremes become more likely. A lender should read Bravo's 57% as "we are less sure it fails", not as good news.

**4. Timing drives the shift; win chances drive the spread.**

| Firm | Win chances only (σ = 0) | Timing only (κ very large) | Both |
|---|---|---|---|
| Alpha: mean / breach | $3,250,766 / 20.7% | $3,385,745 / 20.2% | $3,396,689 / 21.7% |
| Bravo: mean / breach | $3,326,744 / 82.4% | $3,846,694 / 57.0% | $3,846,220 / 57.0% |
| Charlie: mean / breach | $17,838,425 / 1.40% | $17,935,786 / 1.54% | $17,982,337 / 1.84% |

A win-chance range keeps the average where it was (it is centered on the table), so it only widens. A timing range raises the average even though the multiplier averages 1, for two reasons. First, discounting is curved (*convex*): a year earlier gains more value than a year later loses. Second, maturity cuts value off on one side only: a case that speeds up can land before maturity, but one that slows down was already past it. Bravo, with most value just past maturity, gains the most.

## Sensitivity to the settings

| Firm | κ = 5 | κ = 10 | κ = 30 | σ = 0.25 (κ = 10) |
|---|---|---|---|---|
| Alpha breach | 22.7% | 21.7% | 21.4% | 21.3% |
| Bravo breach | 56.6% | 57.0% | 56.8% | 73.5% |
| Charlie breach | 2.63% | 1.84% | 1.79% | 1.51% |

The answer depends far more on the timing range (σ) than on κ, which matches point 4. Even the narrower timing range moves Bravo by 10 points.

## Against the plan's findings test

- **Crossing the 5% watch threshold:** no firm crosses it. Alpha and Bravo are above it both ways, and Charlie is below it both ways (its upper 95% end with ranges is 2.1%).
- **Shared against per-case beyond their 95% ranges:** yes for Alpha and Charlie, no for Bravo.

## Where it shows

- `GET /firms/{id}/simulation?ranges=true`, with the settings echoed back. Off by default, so no existing figure changes.
- **Risk tab:** a *Table values / With assumption ranges* toggle beside the correlation toggle. With ranges on, the headline also gives the table-value figure.
- **What if tab:** each screening result adds a "Breach chance with assumption ranges" row, before and after the case.

**Testing:** 671 passing tests.
