# MDL tracker: plan (written before any tracker code, Dec 16, 2026)

The MDL tracker page shows which multidistrict litigations (MDLs) are growing, which are winding down, and how much of each demo firm's value sits in each one. This plan fixes the rules for its labels and lanes before any code runs on the real reports, so the cut-offs can't be tuned to make the page look a certain way. Results go in `validation/output/mdl_momentum.csv`. The page reads them through the API.

## Data

- **Source:** the JPML's "Pending MDL Dockets by Actions Pending" reports, already parsed by `validation/jpml_parse.py` into `validation/output/jpml_mdl_counts.csv`. That file has one row per report date and MDL, with docket number, name, actions pending and total actions.
- **Reports:** 20 reports from May 16, 2022 to August 3, 2026, at irregular gaps (one month to five months). Reports added later by the Refresh button (step 5) are read the same way.
- **What "pending" counts:** cases currently in the MDL. It rises when new cases are transferred in. It falls when cases settle, are dismissed or are sent back to their home courts. **A change in pending is net:** a stable count can hide many new filings balanced by many resolutions. "Total actions" only grows, and counts every case ever in the MDL.

## Scope

An MDL is tracked if it has **500 or more actions pending** in the latest report, the same size cut as the MDL profiles in Analysis B. An MDL that any demo firm has cases in is also tracked, whatever its size.

## Measures

- **Latest report:** the newest report date in the file.
- **Report a year earlier:** the report whose date is closest to 365 days before the latest report, if one lies within 60 days of that day. If none does, there is no 12-month change, and the label is "Not enough history".
- **12-month change:** pending in the latest report minus pending in the report a year earlier, and the same as a percentage of the earlier figure.
- **Share still pending:** pending ÷ total actions, in the latest report. A low share means most of the MDL's cases have already left it.
- **First listed:** the earliest report that lists the MDL. If that is the first report in the file (May 2022), the MDL is at least that old, but its true start is not known.

## Trend labels

Applied in this order (the first that fits wins):

| Label | Rule |
|---|---|
| New | Not listed in the report a year earlier (the MDL was created within the year) |
| Not enough history | No report a year earlier exists (see Measures) |
| Fast | Pending up 25% or more over 12 months |
| Growing | Pending up 10% to 25% |
| Shrinking | Pending down 10% or more |
| Flat | Anything between −10% and +10% |

## Stage lanes

Each tracked MDL goes in one lane, applied in this order:

| Lane | Rule | What it suggests for a lender |
|---|---|---|
| Emerging | First listed within the last 24 months, and not already in the first report | Early: few rulings yet, values unknown, long wait |
| Winding down | Pending down 10% or more over 12 months, or share still pending below 50% | Cases leaving the MDL: settlements or dismissals under way |
| Growing | Pending up 10% or more over 12 months | More claimants sharing the same defendants; usually a longer wait |
| Mature | Everything else | Steady size, cases mostly still pending |

## What the page may and may not claim

- Labels describe the JPML counts only. "Winding down" does not mean the cases settled: dismissals and remands also reduce pending counts. Where the federal court data (Analysis B) has a recovery figure for the MDL, the page shows it beside the label.
- The lanes are this project's own rules, not an industry standard, and the page links to this plan.
- With reports only every one to five months, the page shows 12-month change, never "new this week".

## Tests (on small hand-made tables, before the real file)

- The report a year earlier is the closest within 60 days, and none is chosen outside that window.
- Each label and each lane, at and on each side of its cut-off (for example +25% is Fast and +24.9% is Growing).
- An MDL missing from the year-earlier report is New; one present in the first report is never Emerging.
- Scope: an MDL under 500 pending is dropped unless a demo firm holds cases in it.
