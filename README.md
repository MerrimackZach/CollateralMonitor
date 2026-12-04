# CollateralMonitor
Litigation portfolio collateral monitoring and valuation platform. This is built on synthetic data. 
## Build Log

### Day 1: Project setup

**Goal:** Stand up the project foundation for a litigation portfolio collateral monitor (valuation, borrowing base, and covenant tracking on synthetic data).

**Done**
- Created the GitHub repo with an MIT license and Python `.gitignore`
- Set up the project structure: `api/` (app, engine, migrations, tests), `web/`, `data/`, `docs/`
- Added Docker Compose to run PostgreSQL 16 locally
- Created a Python virtual environment with FastAPI, SQLAlchemy, Alembic, pandas, NumPy, pytest, and ruff

**Design decisions**
- Financial logic lives in `api/engine/`, separate from the web layer, so it can be tested on its own
- Lending rules (advance rates, concentration limits) will be stored in database tables instead of hard-coded
- Stage-transition logic will sit behind an interface so a more refined model can be swapped in later

**Concepts covered**
- Contingency-fee cases as collateral, advance rates, borrowing base, concentration limits, covenants

**Next:** Phase 1, SQLAlchemy models and the first Alembic migration.
----------------------------------------------------


### Day 2: Data model, valuation engine, borrowing base, and covenants

**Goal:** Build the core of the platform: database schema, synthetic data, valuation, borrowing base, and covenant checks (Phases 1-3).

**Done**
- **Data model:** 6 SQLAlchemy models (firms, facilities, cases, advance rates, concentration limits, valuations) with 2 Alembic migrations. Money is stored as exact decimals, not floats.
- **Synthetic data:** a seeded generator and an idempotent seed script that load 3 demo firms (about 700 cases total) with different sizes and risk profiles. All data is synthetic and the assumptions are documented in `docs/assumptions.md`.
- **Valuation engine:** expected fee and present value per case, using stage probabilities, time to resolution, and a 12% discount rate. Stage logic sits behind a `TransitionModel` interface so a more refined model can be swapped in later.
- **Borrowing base:** advance rates by case type, with single-case (10%), case-type (60%), and per-jurisdiction (25%) concentration caps applied in a defined order. Available credit is capped by the facility commitment.
- **Covenants:** minimum collateral coverage ratio (1.50x) and a borrowing base deficiency check.
- **Database-to-engine loader and report script:** run the whole pipeline on the seeded firms and print results.

**Testing:** 26 unit tests, all passing (`python -m pytest` from `api/`). They include a hand-checked valuation example, concentration cap edge cases, cap ordering, ineligible case types, empty portfolios, and covenant boundary conditions.

**Results (synthetic portfolios)**

| Firm | Present value | Borrowing base | Available credit | Coverage |
|---|---|---|---|---|
| Alpha | $7.40M | $1.72M | $225k | 2.99x |
| Bravo | $10.38M | $2.86M | $0 | 2.67x |
| Charlie | $31.85M | $11.50M | $3.50M | 3.64x |

**Findings**
- Bravo passes the 1.5x coverage covenant but is **$139k over-advanced** against its borrowing base. The two tests catch different risks, so the model tracks both.
- Alpha's three class actions all hit the single-case cap, which excluded 38% of its present value before the jurisdiction cap trimmed it further. A few large cases can dominate a portfolio that looks diversified by case count.
- Charlie, the most diversified firm, had the smallest share of value excluded (9%).

**Design decisions**
- Financial logic lives in `api/engine/` with no database or web dependencies, so it can be tested in isolation.
- Lending rules (advance rates, concentration limits) are stored in tables instead of hard-coded.
- Ineligible case types are removed before caps apply, so they can't use up another cap's room.

**Next:** Phase 4, Monte Carlo simulation, to estimate how often collateral falls short of the outstanding balance.

---

### Day 3: Monte Carlo simulation (Phase 4)

**Goal:** Estimate the range of possible portfolio values, not just one expected value, and measure how often collateral would fall short of what is owed.

**Done**
- **Single-case simulator:** each scenario rolls win or loss for a case, draws a random resolution time (lognormal, centered on the Phase 2 expected time), and discounts the fee at 12%.
- **Portfolio simulation:** sums every case's value within each scenario, then reports the mean, P10, P50, P90, and the shortfall probability (share of scenarios where value falls below the outstanding balance). One seeded random generator makes every run reproducible.
- **Adapter:** converts engine case inputs into simulation inputs through any `TransitionModel`, so the stretch-phase model will plug in unchanged. This is also the one place `Decimal` money becomes `float`.
- **Shared shock (correlation):** cases of the same type share one random factor per scenario (a one-factor Gaussian copula), so mass torts tend to win or lose together. Each case keeps its own win probability, so averages barely move while the spread widens. PI cases stay independent.
- **Report script:** runs every seeded firm under three settings: independent, moderate (mass tort 0.30, class action 0.20), and high (mass tort 0.60, class action 0.40).

**Testing:** 41 tests, all passing (15 new, 26 from Phases 1-3). They include a check against theory (two fair-coin cases at correlation 0.9 should both win about 43% of the time), identical results from identical seeds, and a cross-check of the simulated mean against the hand-checked Phase 2 valuation.

**Results (synthetic portfolios, 10,000 scenarios, seed 42, $M)**

| Firm | Phase 2 value | Outstanding |
|---|---|---|
| Alpha | 7.40 | 1.50 |
| Bravo | 10.38 | 3.00 |
| Charlie | 31.85 | 8.00 |

| Firm | Correlation | Mean | P10 | P50 | P90 | Shortfall |
|---|---|---|---|---|---|---|
| Alpha | independent | 7.44 | 3.83 | 7.32 | 10.77 | 0.00% |
| Alpha | moderate | 7.46 | 3.57 | 7.38 | 10.88 | 0.02% |
| Alpha | high | 7.45 | 2.94 | 7.46 | 10.96 | 0.05% |
| Bravo | independent | 10.49 | 6.00 | 11.05 | 14.60 | 0.00% |
| Bravo | moderate | 10.50 | 5.72 | 10.83 | 15.05 | 0.22% |
| Bravo | high | 10.52 | 5.35 | 10.85 | 15.59 | 1.61% |
| Charlie | independent | 32.06 | 23.25 | 32.01 | 40.08 | 0.00% |
| Charlie | moderate | 32.02 | 21.64 | 32.30 | 41.35 | 0.00% |
| Charlie | high | 32.04 | 19.89 | 32.63 | 42.27 | 0.00% |

Nine simulations of 10,000 scenarios (90,000 total) ran in 0.60 seconds, including database loads.

**Findings**
- Simulated means stay within 1.3% of the Phase 2 values in every run. They sit slightly above because random timelines are discounted one by one, and averaging those discounts gives a bit more than discounting the average timeline.
- Correlation changes the spread, not the average. Going from independent to high, P10 falls 23% for Alpha, 11% for Bravo, and 14% for Charlie, while P90 rises.
- Case count is a poor measure of diversification. Class actions are 68% of Alpha's present value, 43% of Bravo's (from just 2 cases), and 50% of Charlie's (spread over 8 cases). Bravo has about 290 cases, yet its spread is nearly as wide as Alpha's.
- Only Bravo shows a meaningful shortfall: 0.22% at moderate correlation and 1.61% at high. It combines a high balance relative to its collateral with a wide spread. Charlie borrows a similar share but has the tightest spread, so it never falls short.

**Design decisions**
- Simulation code lives in `api/engine/` with no database or web dependencies, like the rest of the engine.
- Correlation is set per case type and applied as a shared factor, so each case's win probability is preserved exactly.
- Correlation values are illustrative assumptions, not estimated from data.

**Limitations**
- Fees are fixed at each case's projected fee; only win/loss and timing are random.
- Shortfall compares raw simulated value to the balance. The real covenant uses value counted after concentration caps.

**Next:** covenant breach probability (how often coverage falls below 1.5x under simulation), then Phase 5, the API.

---

### Day 4: REST API, integration tests, and Docker (Phase 5)

**Goal:** Put a web API in front of the engine so a dashboard can use it, and prove it returns the same numbers as the analysis scripts.

**Done**
- **FastAPI app with 14 endpoints** (table below). The analytics endpoints load data with the existing service functions and call the same engine functions as the report scripts, so the API adds no financial logic of its own.
- **Validation at the door:** request bodies are checked against schemas before anything reaches the database or the engine. Case types and stages must come from a fixed list, states must be two capital letters, money must fit the database columns, `filed_date` cannot be in the future, and outstanding balance cannot exceed the commitment.
- **Business rules:** a case cannot move backward in stage, a case can only be reached through the firm that owns it, and a firm that still has cases cannot be deleted.
- **Consistent errors:** 404 for missing records, 409 for conflicts (duplicate firm name, firm with no facility, deleting a firm with cases, stage moving backward), 422 for invalid input.
- **Auto-generated API docs** (OpenAPI) at `/docs`, with a try-it-out button on every endpoint.
- **Money as exact decimal strings** (like `"2861249.48"`), so the engine's exact `Decimal` math is not turned into floats at the last step.
- **CORS** configured for the dashboard's dev server (`localhost:5173`).
- **API container in Docker Compose:** one command now starts the database and the API. The database has a healthcheck, the API waits for it, and the container applies pending migrations at startup.

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | liveness check |
| GET | `/firms` | list firms |
| GET | `/firms/{id}` | firm with case count and credit facility |
| GET | `/firms/{id}/cases` | list cases, with filters and paging |
| GET | `/firms/{id}/valuation` | projected fees, expected fees, present value, by case type |
| GET | `/firms/{id}/borrowing-base` | borrowing base, available credit, coverage ratio, breach flag, deficiency |
| GET | `/firms/{id}/simulation` | Monte Carlo run with scenario count, seed, and correlation settings |
| POST | `/firms` | create a firm and its facility |
| PATCH | `/firms/{id}/facility` | update commitment, balance, or minimum coverage |
| DELETE | `/firms/{id}` | delete a firm that has no cases |
| POST | `/firms/{id}/cases` | add a case |
| GET | `/firms/{id}/cases/{case_id}` | fetch one case |
| PATCH | `/firms/{id}/cases/{case_id}` | update stage, fee, or jurisdiction |
| DELETE | `/firms/{id}/cases/{case_id}` | delete a case |

**Testing:** 101 tests, all passing (60 new today, 41 from Phases 1-4).

| File | Tests | Covers |
|---|---|---|
| `test_api.py` | 41 | every endpoint, validation rules, and API results checked against the report numbers |
| `test_edges.py` | 14 | firms with no facility, filters and paging, fee ranges, the data generator, the report scripts, re-running the seed |
| `test_errors.py` | 5 | duplicate names, case load order, CORS |
| Earlier phases | 41 | valuation, borrowing base, covenants, simulation |

Each API test runs inside a database transaction that is rolled back when the test ends, so tests create and delete firms freely and the seeded demo data is never changed. Line coverage is 97% across `app` and `engine`. Every API and engine module is at 100%. The uncovered lines are the entry points of the command-line scripts and the part of `seed.py` that creates a brand-new firm, which only runs against an empty database.

**Findings**
- **The API reproduces the analysis scripts.** Valuation, Bravo's borrowing base ($2,861,249.48, coverage 2.67x, deficiency $138,750.52), and the simulation results match the report scripts, and tests now enforce that.
- **A test caught a reproducibility bug.** The simulation gives each case its own slice of one seeded random stream, so the order cases are read in decides which case gets which draws. That order was never specified. Sorting cases by id changed Bravo's results slightly and left Alpha's and Charlie's identical: at moderate correlation Bravo's mean moved from $10,526,278 to $10,501,175 and its shortfall from 0.25% to 0.22%, and at high correlation its shortfall moved from 1.86% to 1.61%. The Day 3 table has been corrected.
- **Small probabilities carry sampling noise.** That shift is within the noise of 10,000 scenarios, so a figure like 1.6% should be read as roughly 1.5% to 1.9%.
- **Coverage is not correctness.** It measures which lines ran. The tests that compare API output against independently produced report numbers gave the most confidence.
- **Database ids are never reused** after a delete, so scripts and tests must read ids from replies instead of assuming them.

**Design decisions**
- The API is a thin layer. All financial logic stays in `api/engine/`, which still has no web or database dependencies.
- Firm creation lets the database's unique constraint decide on duplicate names, instead of checking first and inserting after. Two simultaneous requests cannot both succeed.
- The API's list of allowed case types and stages is a second copy of the engine's, and a test fails if the two ever differ.
- Simulation is a GET with query parameters, because it changes no data and the same seed always gives the same answer.

**Known limitations**
- One credit facility per firm is assumed, and the loaders look firms up by name.
- There is no authentication. The data is synthetic and the API is for local use.
- The simulation holds each fee at the case's projected fee, and the correlation settings are illustrative, not estimated from data.
- The simulation endpoint returns summary statistics only, with no distribution to chart yet.
- Our own errors return `detail` as text, while FastAPI's automatic 422 errors return it as a list. The dashboard will need to handle both.
- The test client shows a deprecation warning from a library dependency. Tests pass, and it should be revisited before shipping.

**Next**
1. Two small additions before the dashboard: covenant breach probability in the simulation (how often coverage would fall below 1.5x, first as a labeled approximation using raw simulated value), and histogram bins in the simulation response so the dashboard can draw the whole distribution.
2. Phase 6, the React dashboard: scaffold in `/web`, typed API client, portfolio overview, composition and concentration charts, case aging view, simulation distribution chart, covenant alert panel.
3. Phase 7, the PDF summary and export button.
4. Phase 8, GitHub Actions CI, README diagram and screenshots, demo, resume bullets.
5. Stretch phase, the richer transition model.

----------------------------------------------------

### Day 5: Dashboard foundation, concentration and aging views, covenant breach probability (Phase 6, part 1)

**Goal:** Start the React dashboard on top of the API, and add the API pieces the dashboard panels need.

**Done**
- **Dashboard foundation:** React and TypeScript on Vite, with ESLint. TypeScript types mirror the API's replies, and money stays an exact decimal string until the moment it is displayed. One small API client turns both of the API's error shapes (a plain message and a list of validation problems) into a readable message. A shared data-loading hook handles loading, errors, and replies that arrive late for a firm the user has already left.
- **Portfolio overview:** five cards (present value, borrowing base, outstanding balance, available credit, coverage ratio) and two status badges. The badges show the two covenant tests separately, because a firm can pass one and fail the other. Badges use symbols as well as color.
- **Concentration endpoint and charts:** `GET /firms/{id}/concentration` returns each jurisdiction's and case type's share of present value plus the five largest cases. The dashboard draws bars with the lending caps marked (10% single case, 60% case type, 25% jurisdiction) and flags anything above its cap.
- **Case aging endpoint and view:** `GET /firms/{id}/aging` sorts cases into age buckets (years since filing), splits each bucket by stage, and lists the five oldest cases. The age is measured to an as-of date that defaults to today and can be pinned for tests. The dashboard shows stacked bars, darker as a case gets further along, and a table.
- **Covenant breach probability and histogram:** the simulation response now includes how often simulated collateral falls below the covenant line (minimum coverage ratio times the balance), plus 30 histogram bins for the distribution chart. No new random numbers are drawn, so every earlier simulation result is unchanged.

| Method | Path | What it does |
|---|---|---|
| GET | `/firms/{id}/concentration` | shares by jurisdiction and case type, plus the five largest cases |
| GET | `/firms/{id}/aging` | cases by years since filing and stage, plus the five oldest |

The simulation endpoint gained `covenant_line`, `covenant_breach_probability`, `bin_edges` and `bin_counts`.

**Testing:** 122 tests, all passing (21 new today, 101 from earlier phases).

| File | Tests | Covers |
|---|---|---|
| `test_concentration.py` | 6 | shares add up to the total, agree with the valuation endpoint, ordering, empty firm |
| `test_aging.py` | 8 | bucket counts against an independent count, every dollar counted once, extreme dates, empty firm, bad input |
| `test_simulation_extras.py` | 7 | histogram accounts for every scenario, breach is at least shortfall, a line set at the median breaches half the time, same seed gives the same result |
| Earlier phases | 101 | valuation, borrowing base, covenants, simulation, API, edge cases, errors |

The test that pins Bravo's exact simulation numbers kept passing after the breach and histogram change, which is the evidence that the new code did not disturb the random draws. Line coverage was last measured at 97% on Day 4 and has not been re-measured since.

**Findings**
- **Alpha is over all three caps at once.** Class actions are 67.7% of its value (cap 60%), California is 47.9% and New York 30.3% (cap 25%), and its three largest cases are 26.8%, 26.6% and 14.3% (cap 10%).
- **The concentration charts overlap.** Two class actions make up about 86% of California's value, and one makes up about 88% of New York's. The three caps are mostly trimming the same dollars, so the charts must not be added together.
- **Aging data checks out.** Alpha's five buckets hold 26, 20, 17, 10 and 0 cases (73 in total), and their present values add up to Alpha's exact total of $7,397,850.35.
- **Breach comes before shortfall.** For Bravo at high correlation, simulated collateral falls below the loan balance in 1.61% of scenarios but below the 1.5x covenant line ($4.5 million) in 6.49%. Both figures carry sampling noise of a few tenths of a point at 10,000 scenarios.
- **The synthetic data ties stage to age perfectly.** Everything under a year old is at "filed", everything from one to two years is in discovery, and so on, so the aging view's main warning sign (old cases stuck at an early stage) cannot appear in this data. That is a limit of the generator, not the code.

**Design decisions**
- The server does the calculating and the dashboard only displays, so the dashboard has no financial logic of its own.
- Concentration and aging bars are plain CSS, with no chart library yet.
- The API container has to be rebuilt after any API code change (`docker compose up -d --build`), because the container does not reload code automatically.

**Known limitations**
- The 10%, 60% and 25% cap lines are hard-coded in the dashboard. The real limits live in a database table that no endpoint exposes yet.
- The breach probability compares raw simulated value to the covenant line. The real covenant counts value after the concentration caps, which is never more than raw value, so the figure is a lower bound.
- Age is measured from the filing date, not from when a case reached its current stage, because the database does not store that.

**Next**
1. Simulation distribution chart: the histogram with the loan balance and covenant line marked, P10/P50/P90 labels, and a toggle between independent, moderate and high correlation.
2. Covenant alert panel, labeling the breach probability as a lower bound.
3. Phase 7, the PDF summary and export button, then Phase 8: CI, README diagram and screenshots, demo.
4. After the build: the post-build testing plan (two tracks: model and public-data testing, and verification and hardening), then the stretch phase.

------------------------------------

### Day 6: Finished dashboard (Phase 6) and how to read it

**Goal:** Finish the dashboard, then explain every number on it and how the numbers connect.

**Done**
- **Simulation panel, redesigned for readability.** A plain-language headline ("Out of 100 simulated futures, about X end below the covenant line and about Y end below the loan balance"), a three-color outcome bar, range bars comparing the three correlation settings, and two collapsible sections: the full histogram (now with y-axis numbers) and a table of statistics. All three settings load together, so the toggle is instant.
- **Covenant alert panel.** A banner showing the worst status (✓ met, ! warning, ✕ action needed) over four checks: coverage covenant, cushion before a breach, borrowing base, and simulated breach risk. Each check explains itself in a sentence. The two badges that used to sit in the overview were removed because this panel replaces them.
- **Phase 6 is complete:** overview, composition and concentration charts, case aging, simulation distribution, covenant alerts.

**Testing:** the API suite is unchanged at 122 passing tests. The dashboard has no automated tests yet. It is checked with the TypeScript build, ESLint, and by comparing displayed numbers to the API and the report scripts.

## How to read the dashboard

The dashboard does no financial calculating. Every number comes from the API, which calls the engine.

```text
cases (synthetic)
  -> valuation:      fee x chance of winning, discounted for time      = present value
  -> concentration caps: limit how much one case, type or state counts = counted value
  -> advance rates:  lend only a slice of counted value                = borrowing base
  -> covenant tests: compare the loan to counted value and to the base
  -> simulation:     replay the future 10,000 times with random wins and timing
  -> dashboard panels
```

Panels and the endpoints that feed them:

| Panel | Endpoint(s) |
|---|---|
| Firm selector and header | `/firms`, `/firms/{id}` |
| Covenant status | `/borrowing-base`, `/simulation` (moderate correlation) |
| Overview | `/borrowing-base` |
| Simulated risk | `/simulation`, three runs |
| Composition and concentration | `/concentration` |
| Case aging | `/aging` |

### One case, by hand

A $40,000 mass tort in discovery has a 65% assumed chance of recovery and about 3.5 years to go. Expected value is $40,000 x 0.65 = $26,000. Discounted at 12% for 3.5 years, it is worth $26,000 / 1.12^3.5, about $17,487 today. The probabilities, durations and the 12% rate are illustrative placeholders, not measured values.

### The three firms

| Firm | Present value | Borrowing base | Outstanding | Available credit | Coverage | Over-advanced |
|---|---|---|---|---|---|---|
| Alpha | $7.40M | $1.72M | $1.5M | $225k | 2.99x | no |
| Bravo | $10.38M | $2.86M | $3.0M | $0 | 2.67x | yes, $138,751 |
| Charlie | $31.85M | $11.50M | $8.0M | $3.50M | 3.64x | no |

### Bravo, step by step

1. **Value.** Projected fees of $23.5M shrink to expected fees of $14.25M after weighting by win probabilities, and to **$10.38M present value** after discounting.
2. **Caps.** Two class actions are about 43% of Bravo's value, so the 10% single-case cap trims each of them to 10% of the firm's total ($1,038,233 each). That excludes **$2.37M**, leaving **$8.02M counted value**.
3. **Advance rates.** The lender counts only a slice of each case type: class actions 35%, mass torts 30%, PI 45%. Applied to counted value, that gives a **$2.86M borrowing base**.
4. **Available credit.** The borrowing base, limited by the $5.0M commitment, minus the $3.0M balance, never below zero. Bravo's base is below its balance, so available credit is **$0**.
5. **Coverage covenant.** Counted value divided by the balance: $8.02M / $3.0M = **2.67x**, against a 1.5x minimum. It passes.
6. **Borrowing base test.** The balance of $3.0M is **$138,751 over** the $2.86M base. It fails.

The two tests give different answers because they ask different questions. Coverage asks whether the collateral is thick enough overall, and the borrowing base asks whether the firm borrowed more than the lending rules allow, after the advance rates cut the lendable amount to a slice of value. A firm can be well covered and still over-advanced.

7. **Cushion.** Counted value minus the covenant line ($1.5 x $3.0M = $4.5M) is about **$3.5M**, or **43.9%** of counted collateral that could disappear before coverage breaks.
8. **Simulation.** The 10,000 futures at high correlation put the typical (P50) portfolio at $10.85M, a bad-but-plausible (P10) outcome at $5.35M, and a good (P90) outcome at $15.59M. Reading the outcome bar: 1.61% of futures end below the loan balance, 6.49% end below the $4.5M covenant line, and so about 93.5% stay above it. The covenant figure counts raw simulated value, not value after caps, so the true figure is higher.

### What the simulation settings do

| Bravo | P10 | P50 | P90 | Shortfall |
|---|---|---|---|---|
| Independent | $6.00M | $11.05M | $14.60M | none in 10,000 |
| Moderate | $5.72M | $10.83M | $15.05M | 0.22% |
| High | $5.35M | $10.85M | $15.59M | 1.61% |

The averages barely move (about $10.49M to $10.52M), but the spread widens, which is the whole point of the correlation setting: cases of the same type tend to win or lose together, so bad outcomes cluster.

### The other panels

- **Concentration.** Alpha is over all three caps at once: class actions are 67.7% of its value (cap 60%), California is 47.9% and New York 30.3% (cap 25%), and its three largest cases are 26.8%, 26.6% and 14.3% (cap 10%). The three charts overlap, because two class actions make up most of California's value and one makes up most of New York's, so shares from different charts must not be added together.
- **Aging.** Alpha's 73 cases fall into age buckets of 26, 20, 17, 10 and 0 cases (as of December 1, 2026), and the dollars add up to its exact present value. Age is measured from the filing date, and the buckets move as time passes because the dashboard measures to today.

**Known limitations**
- The covenant breach probability ignores the concentration caps, so it is a lower bound.
- The warning thresholds (under 15% cushion, or 5% simulated breach risk) are monitoring choices, not lender rules. Since Day 7 they live in the engine and the API reports them.
- The synthetic data ties stage to age perfectly, so the aging view's main warning sign (old cases stuck at an early stage) cannot appear in it.
- The 12% discount rate, the win probabilities and the durations are placeholders. Small probabilities carry sampling noise of a few tenths of a point.
- Screenshots have not been added yet.

**Next**
1. Phase 7: PDF summary and export button.
2. Phase 8: CI, README diagram and screenshots, demo. Retake the screenshots then, since the dashboard changed today.
3. After the build: the post-build testing plan, then the stretch phase.

------------------------------------

### Day 7: The dashboard only displays (calculations moved into the API)

**Goal:** Move the last financial calculations out of the React dashboard and into the engine and API, with tests, so the dashboard only displays.

**Done**
- **Monitoring rules in the engine** (`api/engine/monitoring.py`): the covenant cushion, the two warning thresholds, the four alert checks with an overall level, and the three outcome-bar bands. Pure functions with no database or web code.
- **New endpoint `GET /firms/{id}/covenant-status`:** one reply with each check's level, the cushion, the thresholds, and the moderate-correlation simulation behind the simulated check. The borrowing base and this endpoint share one helper, so they cannot disagree.
- **`/simulation` now returns `outcome_bands`** (above the line, between the line and the loan, below the loan).
- **`/concentration` now returns the firm's real limits** from the database, plus `cap` and `over_cap` on every group and `over_cap` on every top case. The hard-coded 10%, 60% and 25% lines are gone.
- **Dashboard:** the covenant panel makes one request instead of two and only chooses words; the outcome bar, cap lines and ▲ marks come from the API. The dashboard looks the same as before, which is the check that the move worked.

**Testing:** 160 passing tests (122 before, plus 38: 12 engine rules, 16 covenant status, 8 concentration limits, 2 outcome bands). The tests pin both sides of each threshold (exactly 15% cushion is fine, 14.9995% warns even though it rounds to 15.00%), check that the new endpoint agrees with `/borrowing-base` and `/simulation`, and prove the caps come from the database by changing a stored limit inside a test.

**Next**
1. Phase 7: PDF summary and export button. The PDF can reuse `/covenant-status` instead of repeating the rules.
2. Phase 8: CI, README diagram and screenshots, demo. Check the httpx deprecation warning in the test run then.

------------------------------------

### Day 8: One-page PDF summary and export button (Phase 7)

**Goal:** Give each firm an investor-style one-page PDF covering covenant status, valuation and borrowing base, composition, and simulated risk, downloadable from the dashboard.

**Done**
- **Report data** (`api/app/report.py`): `gather_report()` calls the API's own endpoint functions (covenant status, borrowing base, valuation, concentration, and the simulation at three correlation settings), so the PDF can never show a number the dashboard does not.
- **PDF layout** (`api/app/report_pdf.py`): `render_pdf()` lays the data out on one US Letter page with reportlab. It only formats numbers; it never computes them, and it does not import the web layer.
- **Endpoint `GET /firms/{id}/report.pdf`:** returns the PDF as a download named like `collateral-summary-demo-firm-bravo-2026-12-03.pdf`. 404 for a missing firm, 409 without a credit facility.
- **Dashboard:** an "Export PDF summary" button next to the case count, shown only when the firm has a facility.
- **New packages:** reportlab (PDF drawing) and pypdf (reading PDFs back in tests), pinned in `api/requirements.txt`.

**Testing:** 179 passing tests (160 before, plus 19: 6 report data, 8 PDF, 5 endpoint). The PDF tests read each generated file back with pypdf and check that every demo firm fits on one page, that Bravo's borrowing base and deficiency appear, and that a firm name with `&` and `<` prints as written.

**Next**
1. Phase 8: GitHub Actions CI, README architecture diagram, screenshots (retake them; the dashboard has an export button now), demo, resume bullets. Check the httpx deprecation warning then.
2. After the build: the post-build testing plan, then the stretch phase.
