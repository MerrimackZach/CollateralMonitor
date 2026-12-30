# Build log

The project's day-by-day history, moved here from the README on 2026-12-29 so the README could read as one guide. Each entry records what was built, the results, and the decisions behind them, as they happened; numbers in older entries are the ones true at the time (test counts, figures before later model changes).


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
8. **Simulation.** The 10,000 futures at high correlation put the typical (P50) portfolio at $10.85M, a bad-but-plausible (P10) outcome at $5.35M, and a good (P90) outcome at $15.59M. Reading the outcome bar: 1.61% of futures end below the loan balance, 6.49% end below the $4.5M covenant line, and so about 93.5% stay above it. The covenant figure counts raw simulated value, not value after caps, so the true figure is higher. *Updated Day 11:* the outcome bar now applies the caps inside every future, so 12.13% end below the covenant line and about 87.9% stay above it; 6.49% is shown as the before-caps figure.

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
- The covenant breach probability ignores the concentration caps, so it is a lower bound. *(Fixed on Day 11, part 2: the caps are now applied inside every simulated future.)*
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

------------------------------------

### Day 10: How sure are the simulated numbers? (convergence and confidence)

**Goal:** Show how much the Monte Carlo results depend on luck, put an honest range beside every simulated probability, and check whether 10,000 scenarios is enough.

**The idea in plain words.** A simulated probability is a count. "Bravo's covenant breach risk is 6.49%" means 649 of 10,000 simulated futures ended below the covenant line. Run it again with a different random seed and the count changes a little, purely by chance. That wobble is **sampling noise**. Its typical size is the **standard error**, sqrt(p x (1 - p) / n) for a probability p from n scenarios, and it shrinks with the square root of n: 100 times more scenarios gives 10 times less noise.

**Done**
- **Noise measures** (`api/engine/uncertainty.py`): the standard error and a 95% **Wilson interval** for any simulated probability. Wilson is used instead of "estimate plus or minus 1.96 standard errors" because the simple version claims certainty when nothing happens: 0 breaches in 10,000 would give a range of 0% to 0%. Wilson still gives an honest upper bound (0% to about 0.04%).
- **Ranges in the API:** `/simulation` now returns `shortfall_interval` and `breach_interval` (standard error, low, high) beside the two probabilities, and `/covenant-status` returns the breach range with its alert. Both are left out when nothing is outstanding, because a 0% with no loan is a fact, not an estimate.
- **Convergence study** (`api/engine/convergence.py`, `api/app/convergence_report.py`): runs every firm at 1,000, 10,000 and 100,000 scenarios, 5 times each with a different seed (42 to 46), at the high correlation setting, and writes the tables to [`docs/convergence.md`](convergence.md). Changing only the seed changes nothing about the portfolio, so any difference between the 5 runs is pure noise.

**Testing:** 202 passing tests (180 before, plus 22: 11 for the noise measures, 4 for the ranges in the API, 7 for the study). The most important one checks what "95%" means: it simulates 2,000 runs of 10,000 scenarios with a known true probability of 2% and confirms the interval contains the truth 93% to 97% of the time. Another runs Bravo at 1,000 and 100,000 scenarios and confirms the range narrows to about a tenth.

**Results (high correlation, covenant breach probability, 5 seeds per size)**

| Firm | Scenarios | Average across seeds | Lowest to highest seed | One run's 95% range | Seconds per run |
|---|---:|---:|---:|---:|---:|
| Alpha | 1,000 | 4.08% | 3.30% to 4.70% | ± 1.23 pts | 0.003 |
| Alpha | 10,000 | 3.42% | 3.19% to 3.65% | ± 0.36 pts | 0.017 |
| Alpha | 100,000 | 3.36% | 3.26% to 3.46% | ± 0.11 pts | 0.179 |
| Bravo | 1,000 | 6.38% | 5.10% to 7.90% | ± 1.52 pts | 0.008 |
| Bravo | 10,000 | 6.28% | 5.65% to 6.49% | ± 0.48 pts | 0.068 |
| Bravo | 100,000 | 6.28% | 6.22% to 6.33% | ± 0.15 pts | 0.693 |
| Charlie | all sizes | 0.00% | no breaches in any run | 0% up to 0.38% at 1,000 | up to 0.809 |

"pts" means percentage points: 6.5% and 6.0% differ by 0.5 points. The full tables, including P10, are in `docs/convergence.md`.

**What the numbers mean**
- **10,000 scenarios is enough for the app's decisions; 1,000 is not.** The dashboard warns when simulated breach risk reaches 5%. At 10,000 scenarios Bravo stayed above 5% on every seed (lowest 5.65%) and Alpha stayed below it (highest 3.65%), so the warning never depends on luck. At 1,000, Bravo's lowest seed fell to 5.10% and Alpha's highest reached 4.70%, both close enough to the line that a different seed could flip the warning.
- **The ranges the API reports are honest.** One run's range predicts how far results move between seeds, and the observed spread matches: for Alpha at 10,000 scenarios, a range of ± 0.36 points predicts the 5 seeds will span about 0.43 points, and they spanned 0.46.
- **The square-root rule holds on real portfolios.** Each 10 times more scenarios narrowed the range about 3.2 times: Alpha ± 1.23, ± 0.36, ± 0.11 points; Bravo ± 1.52, ± 0.48, ± 0.15.
- **The bad-case value settles too.** Bravo's P10 across seeds spanned $0.53M at 1,000 scenarios, $0.28M at 10,000 and $0.04M at 100,000, while its average stayed near $5.40M.
- **The dashboard's 6.49% for Bravo is a slightly high draw.** It comes from seed 42. The settled value (100,000 scenarios, averaged over seeds) is 6.28%. The 6.49% still sits inside its own range of 6.02% to 6.99%, which is exactly what the new ranges are there to show.
- **More scenarios cost time.** 100,000 scenarios take 0.2 to 0.8 seconds per run against 0.02 to 0.08 at 10,000: ten times the time for about 3.2 times less noise. 10,000 stays the default for the interactive dashboard.
- **Charlie never breached** in any of the 555,000 simulated futures. For a count of zero, the range is one-sided: from 0% up to a small upper bound, not plus or minus.

**Next**
1. Show the new ranges in the dashboard (simulation panel and covenant alert) and the PDF's risk table, and rebuild the Docker container.
2. Note the simulation size choice in `docs/assumptions.md`, add the zero-count note to the study's "How to read it", and check the item off the checklist.
3. Then scenario analysis, test strength and the clean-environment tests.

### Day 11: The ranges reach the dashboard and the PDF

**Goal:** Finish the convergence-and-confidence item: show Day 10's 95% ranges wherever a simulated probability appears, and write down why the simulation runs 10,000 scenarios.

**Done**
- **Dashboard:** the Simulation panel's shortfall and breach cards carry a "95% range" note, and the covenant alert's simulated-breach sentence says where the true share likely lies. The dashboard had been computing its own "± pts" margin with the simple formula, the one that collapses to zero for a zero count. That code is gone: the dashboard now only formats the `low` and `high` the API sends, in line with Day 7.
- **PDF:** the risk table shows each probability with its range, such as Bravo's high-correlation breach risk of "6.5% (6.0% to 7.0%)". The probability columns were widened (and the short P10/P50/P90 columns narrowed) so each range fits on the same line, because a second line per row would have pushed the summary onto a second page.
- **Zero counts:** when no simulated future breaches, the range is one-sided and reads "under 0.4%" (1,000 scenarios) or "under 0.1%" (10,000). Floating-point rounding leaves the lower end as a speck such as 1e-17 rather than exactly 0, so the formatters treat anything below 1e-9 as zero. A quick check caught this before it shipped as "0.0% to 0.0%".
- **Docs:** `docs/convergence.md` explains the one-sided range for Charlie, and `docs/assumptions.md` has a "Simulation size" section: why 10,000 scenarios, why not 100,000, and what the ranges do and do not cover.

**Testing:** 204 passing tests (202 plus 2): one checks the range wording, including the zero-count cases; one renders Bravo's PDF, reads its text back and checks that every row shows the API's own range.

**What the numbers mean**
- A range covers sampling noise only: how far a different seed could move a figure. It says nothing about whether the 12% discount rate or the win probabilities are right; the post-build testing plan checks those next.

### Day 11, part 2: The exact covenant test

**Goal:** Stop showing a lower bound. The coverage covenant counts collateral after eligibility and the concentration caps, but the simulated breach risk compared raw value with the covenant line. Apply the caps inside every simulated future and see what the old figure was missing.

**The idea in plain words.** The caps limit how much one case (10%), one jurisdiction (25%) or one case type can count. In a simulated future where several cases lose, the firm's total shrinks, so a winning case that was safely under 10% can end up over it. Concentration rises exactly when things go badly, and the old figure could not see that.

**Done**
- **Caps per future** (`api/engine/scenario_caps.py`): the same rules as the borrowing base, in the same order, applied to thousands of futures at once with numpy. Each cap is measured against that future's own total. A test feeds it today's present values as one future and checks it matches the Decimal borrowing base to the cent, across 10 combinations of caps.
- **A replay instead of a big table** (`api/engine/simulation.py`): keeping every case's value in every future would take about 525 MB for Charlie at the API's 200,000-future limit. Instead, the seeded futures are drawn a second time once each future's total is known, capping each case as it arrives and keeping one running sum per (jurisdiction, case type). Memory stays small at any size; a run takes about twice as long. A guard checks that the replay drew exactly the same futures.
- **Comparison report** (`python -m app.exact_covenant_report`, results in [`docs/exact_covenant.md`](exact_covenant.md)).
- **API:** `/simulation` and `/covenant-status` add `exact_breach_probability` and `exact_breach_interval`; the old fields stay as the before-caps figures, so nothing that read them breaks. The outcome bands use the exact figure.
- **Alert rule:** the simulated breach warning now fires when the upper end of the exact figure's 95% range reaches 5%, so a risk that high cannot be ruled out.
- **Dashboard and PDF:** the exact figure is the headline, with the before-caps figure beside it as a smaller note (dashboard) or its own "Before caps" column (PDF). When a warning comes from the range rather than the figure, the alert sentence says so.

**Testing:** 249 passing tests (204 plus 45): 17 for the caps per future (hand-checked futures, agreement with the borrowing base, counted never above raw), 10 for the replay (it matches the full table, exact is never below the old figure, nothing else changes), 4 for the report, 13 for the API and the alert rule, 1 for the PDF. Deliberately broken versions of the code (skipping the jurisdiction cap, using one fixed total, counting ineligible types, replaying with another seed) each made tests fail.

**Results (10,000 futures, seed 42; the alerts use the moderate setting)**

| Firm | Correlation | Before caps | Exact, after caps (95% range) | Warning |
|---|---|---:|---:|---|
| Alpha | Moderate | 2.15% | 6.75% (6.27% to 7.26%) | none -> yes |
| Alpha | High | 3.46% | 9.02% (8.47% to 9.60%) | none -> yes |
| Bravo | Moderate | 3.05% | 4.89% (4.48% to 5.33%) | none -> yes (range rule) |
| Bravo | High | 6.49% | 12.13% (11.50% to 12.78%) | yes -> yes |
| Charlie | Moderate | 0.00% | 0.59% (0.46% to 0.76%) | none -> none |
| Charlie | High | 0.00% | 2.03% (1.77% to 2.33%) | none -> none |

**What the numbers mean**
- **The old figure hid a warning.** Alpha's simulated breach risk at the alert setting is 6.75%, not 2.15%. The dashboard said Alpha was clear on this check; by the loan's own way of counting collateral, it is not.
- **The understatement is large where it matters most.** Bravo's high-correlation risk nearly doubles, from 6.49% to 12.13%.
- **"0.00%" was not zero risk.** Charlie never breached on raw value, but 2.03% of its high-correlation futures breach once the caps are applied.
- **The less of a firm's value counts today, the bigger the gap.** Today the caps leave 60.6% of Alpha's present value counting, 77.2% of Bravo's and 91.4% of Charlie's, and the gaps at high correlation are 5.56, 5.64 and 2.03 points. Correlation widens the gap at every firm, because more futures land near the line, where the caps decide the outcome.
- **Bravo sits within noise of the warning line.** Its exact moderate figure, 4.89%, has a range that reaches 5.33%, so a different seed could put it on either side of 5%. That is why the alert uses the upper end of the range, and it corrects the Day 11 note that 10,000 futures keeps every warning clear of the line: that held for the before-caps figures only.

**Design decisions**
- **Caps against each future's own total,** the way the borrowing base measures them against total present value. Fixing each cap at today's dollar amount would be simpler but would miss the rising concentration in bad futures.
- **New API fields instead of changing what old ones mean,** so anything reading the old fields keeps working.
- **Warn on the upper end of the range** (a cautious "cannot rule it out" rule). A smaller simulation, with a wider range, would warn more readily; the alerts always run the same size, and `docs/assumptions.md` says so.

**Next**
1. The rest of Track A (verification): property-based tests (hypothesis), then the clean-clone check.
2. Then the public-data items at the top of Track B.

### Day 12: Property-based tests

**Goal:** Check the rules hold for any portfolio, not just the three demo firms. A normal test checks one example chosen by hand; a property-based test states a rule that must always be true and lets a library (hypothesis) invent hundreds of random portfolios to try to break it. When one fails, hypothesis shrinks it to the smallest portfolio that still fails, which makes the bug easy to read.

**Done**
- **12 property tests** (`api/tests/test_properties.py`): random cases (fees from $1 to $5M across five states), portfolios of 0 to 25 cases, and random facility terms with each cap switched on or off. Each property runs 150 random examples (the slower simulation check runs 25).
- **The rules checked:** available credit is never negative and never above the borrowing base; counted value is between zero and present value, and counted plus excluded equals present value; the base is never more than counted value times the highest advance rate; the order of cases does not change the answer; more debt never frees up credit; doubling every fee doubles the value; a higher discount rate lowers value; the overall alert level is the worst single check, and a breach shows exactly when a covenant fails; the per-future caps agree with the Decimal borrowing base; a capped future never counts more than its raw value; and the exact breach figure is never below the before-caps figure.
- **Known interactions written down** (`docs/assumptions.md`, "Known interactions"): two behaviors the tests found that are working as designed.

**Testing:** 261 passing tests (249 plus 12). Deliberately broken versions of the code (allowing negative credit, ignoring the discount rate, skipping the single-case cap) each made a property test fail.

**What the tests found**
- **Order can move the answer by one cent.** The jurisdiction cap scales values pro rata, and adding those scaled values in a different order can land on a half cent that rounds the other way. The order test allows one cent for this.
- **Adding a case can lower counted value when caps overlap.** The jurisdiction cap runs before the case-type cap, so a new case can push its state over 25% and shrink other cases in that state, which then changes how much of the type cap is used. A pinned test records a small example (counted value falls from $315.00 to $243.57). The caps run in the order written in `docs/assumptions.md`, so the engine stays as it is.

**Design decisions**
- **Document, don't "fix," the two interactions.** Both follow from applying the caps in their documented order; changing the order would change the rules, not fix a bug.
- **Tolerances are stated in cents,** never hidden: one cent for order, one cent per case for doubling fees.

**Next**
1. The clean-clone check (mostly covered by setting up the MacBook; the Node version note above closes the gap it found).
2. Then Track B: public court data (FJC Integrated Database, uscourts.gov caseload tables, JPML MDL reports), the Roundup and Paraquat case studies, and a Tableau Public dashboard.

### Day 12, part 2: Clean-clone check

**Goal:** Prove that someone with only the README can run the project. CI already builds and tests a fresh machine on every push; this check covers what CI does not: a person following the written steps, and the dashboard.

**Done**
- Cloned the repo into a new folder with a different name (`CollateralMonitorClean`), so Docker Compose created its own containers and an empty database volume instead of reusing the working copy's data. The working copy was stopped first, since both use ports 5432 and 8000.
- Followed the README's quick start and test steps word for word: `docker compose up -d --build`, the seed, a new venv, `pip install -r requirements.txt`, the test run with coverage, then `npm ci && npm run dev`.

**Results**
- The image built from scratch and the migrations ran on start; the seed loaded 73, 292 and 328 cases for Alpha, Bravo and Charlie, the same as the working copy (the generator is seeded).
- **261 tests passed with 98% line coverage**, installing only from the pinned `requirements.txt` (including hypothesis).
- The dashboard started on Node 26 and showed the same figures as the working copy for all three firms.
- The one gap found earlier, on the MacBook, was the Node version: Node 18 cannot run Vite 8. The quick start now states Node.js 22.12 or newer.

**Notes**
- `npm ci` reports one low-severity advisory and a notice that `fsevents` (a macOS file-watching helper Vite uses) has an install script. Neither affects the build; dependency updates are left for a separate, tested change rather than an automatic `npm audit fix`.

**Next**
Track A (verification) is complete. Next is Track B: public court data sources and a download script.

### Track B: Testing the model against public court data

**Goal:** Check the model's assumptions (how long cases take, how often they recover) against real federal court records, show what the differences would do to a loan, and present it in a PDF and a dashboard page a lender can read.

**The idea in plain words.** The model was built from illustrative assumptions. Federal courts publish every civil case: when it was filed, how it ended and when. If the assumptions are reasonable, a typical case in the model should look like a typical case in the courts. Every comparison and its pass mark was written down and committed before the analysis ran, so the results could not be tuned to pass.

**Done**
- **Sources and download** (`validation/sources.csv`, `validation/download.py`): 25 public files (the FJC Integrated Database civil file, uscourts.gov tables, 20 JPML multidistrict litigation reports, the codebook), saved with a SHA-256 fingerprint each. `validation/extract_idb.py` keeps only the columns needed and no party names. A check rebuilds the courts' own FY2025 duration table exactly (355,243 cases, 15.6-month median).
- **Six tests** ([plan](public_data_validation_plan_2.md)): median time and share open at 3 years, recovery, the whole survival curve, fitted lognormal parameters, time left for cases already 12 and 24 months old, and a narrowed recovery estimate. Results: [part 1](public_data_validation.md), [part 2](public_data_validation_2.md).
- **A sensitivity check** ([results](public_data_sensitivity.md)): thousands of cases were "closed" on paper the day they were filed (statistical closings). The check reruns the tests with those left out.
- **What drives speed** ([Analysis A](public_data_drivers.md)): Cox models by nature of suit, court, filing year, how the case arrived and pro se, with court names read from the FJC codebook.
- **Mass torts, MDL by MDL** ([Analysis B](public_data_mdls.md)): every MDL with 500+ cases on its own, under its JPML name.
- **What it costs** ([Analysis C](public_data_revaluation.md)): the demo firms re-valued with the app's own valuation, borrowing-base and covenant code under public-data what-ifs (`api/engine/public_scenarios.py`). Nothing in the app's assumptions changed.
- **PDF report** ([docs/public_data_report.pdf](public_data_report.pdf), `cd api && python -m app.public_data_pdf`): a one-page lender summary with confidence labels, comparison charts, an MDL map, a worked example and a glossary. Every sentence is built from the result files.
- **Dashboard page:** a Portfolios / Public data switch. `GET /public-data` feeds the page; `GET /public-data/report.pdf` downloads the PDF.

**Testing:** 379 passing tests (261 after Track A). New tests cover every analysis on small hand-made datasets with known answers, the Cox fit recovering a planted effect, every sentence of the summary, the PDF's sections (read back from the file), and both endpoints, including a clear error when the result files are missing.

**Results**

| Measure | PI | Class action | Mass tort |
|---|---:|---:|---:|
| Median months from filing, model / courts | 21.2 / 12.3 | 42.4 / 6.6 | 52.9 / 25.0 |
| Spread of times (lognormal sigma), model / courts | 0.50 / 1.54 | 0.50 / 1.46 | 0.50 / 3.10 |
| Chance of recovery, model / courts | 65% / 60.8% | 45% / 42.1% | 55% / 60.2% |

**What the numbers mean**
- **Timing is cautious on average but the wrong shape.** The model expects cases to end in a narrow window; real cases end over years, and older cases have more time left, not less (PI cases still open at 24 months had a median of 17.7 months to go; the model says 5.3).
- **Recovery is close on average.** All three groups pass, but the mass-tort result moves to 69.2% when paper closures are left out, so it is not robust.
- **Which litigation a case is in matters most.** The pooled mass-tort numbers are mostly the 3M earplug MDL (105,688 of 266,324 cases). The typical MDL had not resolved half its cases after five years, and recovery so far runs from 0% to 97% across MDLs.
- **The loan:** no public-data scenario breaks a covenant for any demo firm (lowest coverage 2.04x), but Bravo, mostly mass torts, loses 20.4% of its borrowing base under typical-MDL recovery, and its shortfall grows from $138,751 to about $723k.

**Next**
1. Comparable public cases: for any case, find the public cases most like it and project its time left and recovery from its current age.
2. Then the rest of Track B: the backtest, hundreds of synthetic firms, stress tests and assumption ranges.

### Track D: Comparable public cases

**Goal:** For any case, entered by hand or picked from a firm's portfolio, show the public cases most like it, and what they suggest about its time left and its chance of recovery.

**The idea in plain words.** The model gives every case of a type and stage the same outlook. Real cases differ by litigation and court. So the app finds the closest public cases and asks how they turned out from the same age.

**Done**
- **A committed file of public cases** (`validation/export_public_cases.py` → `validation/output/public_cases.csv.gz`): 417,678 cases in 1.4 MB, loaded into memory by the API instead of a Postgres table.
- **Matching** (`api/engine/comparables.py`): the same MDL docket first, then nature of suit and court, then nature of suit, then case type. It loosens until 200 cases are still open at the case's current age, and projects time left and recovery with Kaplan-Meier.
- **Endpoints and screen:** `GET /public/options` and `POST /public/compare`, with the model's value beside the comparables' value and any figure resting on fewer than 30 cases flagged. The Compare a case form sits on the Public data page, and every row of a firm's Largest and Oldest cases tables has a Compare button.

**Testing:** 394 passing tests.

### Track D: MDL tracker

**Goal:** Show the momentum of the large MDLs (multidistrict litigations, where thousands of similar federal cases are grouped before one judge), and each demo firm's exposure to them.

**Done**
- **Real dockets for the demo mass torts** (migration `4c2f8e1a9b3d`): each assigned to one of 7 real MDLs, with a fingerprint test proving no existing figure changed.
- **Momentum** (`validation/mdl_momentum.py`): trend labels and stage lanes from the JPML's pending-MDL reports, by rules committed in [docs/mdl_tracker_plan.md](mdl_tracker_plan.md) before the code. `GET /public/mdl-tracker` adds a firm's exposure per MDL.
- **A real refresh** (`api/app/pipeline.py`, `GET /public/pipeline`, `POST /public/pipeline/refresh`): downloads new JPML reports into `validation/live/`, which Git ignores. The first refresh added the September to December 2026 reports, 24 in all.
- **Screen:** the MDL tracker tab is a dark stock-ticker page (stats strip, scrolling tape, lane chips, sorting, firm filter and a quote view per MDL). A chord-diagram refresh ring in the corner of every tab shows when the data was last checked.

**Testing:** 436 passing tests.

### Track B: Backtest against a simple benchmark

**Goal:** Find out whether the model's predictions beat a one-average-for-every-case benchmark, on cases whose outcomes are already known.

**The idea in plain words.** Freeze the court data at an earlier date, predict what will happen to the cases open then, and score the predictions against what actually happened. The plan, the tests and the pass marks were committed before any backtest code ([plan](backtest_plan.md), commit `6b2ec68`). An early rehearsal accidentally saw real benchmark averages; an addendum records that, and later rehearsals used invented data.

**Done**
- **Scoring** (`validation/backtest_scoring.py`): the Brier score, log loss and a 10-bin calibration check, with a cluster bootstrap over MDLs and courts (2,000 draws, seed 42). A model passes only if the whole 95% range of its difference from the benchmark is below zero.
- **Freezing and predicting** (`validation/backtest_predictors.py`): freeze dates of 2024-09-30 (the headline), 2023 and 2025, with a leak test that scrambles the future and checks nothing changes.
- **One real run** (commit `41e8396`), results in [docs/backtest.md](backtest.md).

**Results**
- **Comparable cases beat the benchmark** on all three tests: ending within 12 months, ending within 24 months, and recovery.
- **The stage model tied the benchmark on all three and was badly miscalibrated.** It predicted 5.0% of open cases would end within 12 months; 46.9% did. Every open 3M earplugs case (39,462) ended in that window.

**Testing:** 493 passing tests.

### Track B: Recalibration and dated assumption versions

**Goal:** Use the court data to improve the assumptions, without letting the data overrule judgment: show every change and its effect before anything applies, and apply only on a person's approval, as a dated version.

**The idea in plain words.** Credibility weighting blends the data with the current assumption: Z = n / (n + k), where n counts the independent groups behind a figure and k says how much evidence it takes to move it. The backtest picks k. A case type's timing or recovery changes only if the blend beat the current assumption in the backtest. Every rule was written in [docs/recalibration_plan.md](recalibration_plan.md) before the code, and every later choice went into a dated addendum.

**Done**
- **Step 2:** timing curves measured from the public data, a credibility blend, and effective group counts, so one giant MDL doesn't count as thousands of independent cases.
- **Step 3:** k chosen by backtest (timing 0, recovery 10), and the blend tested. Results in [docs/recalibration.md](recalibration.md).
- **Step 4:** valuation and simulation read whole timing curves; with version 1, every firm's figures are unchanged (identical fingerprint).
- **Step 5:** assumption versions stored in Postgres (proposed, approved or rejected; never changed once decided), a before-and-after review for every firm, a three-step split of each change (discounting, timing, recovery), warnings, and a safe / middle / aggressive lending range with a 21-step slider.
- **Step 6:** every firm page, the firm PDF (its footer names the version) and the Compare form use the version in force; the Assumptions tab shows the review and takes the decision.

**Results**
- **What the blend passed:** personal injury timing and recovery, and class action timing. Class actions ending within 12 months: blend 53.4%, actual 53.0%, version 1 9.0%. Mass torts stayed as they were.
- **Version 2 approved Dec 21**, with a written reason, because Alpha's borrowing base rises.

| Firm | Borrowing base, version 1 → 2 | Safe borrowing base | Loan |
|---|---:|---:|---:|
| Alpha | $1,724,874 → $1,757,050 | $1,451,839 | $1,500,000 (above safe: watch) |
| Bravo | $2,861,249 → $2,832,377 | $2,000,894 | $3,000,000 |
| Charlie | $11,495,204 → $11,453,615 | $9,506,114 | $8,000,000 |

- **Late-stage cases end slower than assumed.** Personal injury settlement-talks recovery fell from 88% to 71.4%. 32% to 39% of late-stage cases are still open where the data ends, so the review also shows every borrowing base with the assumed tail at half speed.

**Testing:** 597 passing tests.

### Dashboard cleanup

**Goal:** A less crowded dashboard that is easier to read.

**Done:** layout sketches agreed first. Each firm page now has a header with a covenant badge, a strip of five key figures (borrowing base, outstanding, available credit, coverage, breach chance) and sub-tabs (Summary, Risk, Concentration, Aging). The Summary holds the lending range and the covenant checks. Public data has sub-tabs too, with Compare a case first.

**Next**
1. Scenario analysis and stress tests: what if the largest case, or the three largest, or every mass tort loses?
2. What-if screening: a prospective case's effect on the borrowing base, concentration and covenants, without saving it.

### Track B: Stress tests and sensitivity

**Goal:** Show what the loan looks like if specific things go wrong, and which input matters most.

**Done** ([docs/stress_tests.md](stress_tests.md))
- **Seven scenarios,** applied exactly, with no randomness: the largest case loses, the 3 largest lose, the largest MDL loses, every mass tort loses, every class action loses, every case pays 2 years later, and a severe mix. A lost case counts for nothing, and the concentration caps are worked out again on what is left. `GET /firms/{id}/stress-tests`.
- **One-at-a-time sensitivity:** the discount rate, win chances, correlation and advance rates, each moved one notch worse and better, with 10,000 simulated futures per notch. `GET /firms/{id}/sensitivity`.
- **A Stress sub-tab** on each firm page, with the scenario table and two tornado charts (borrowing base and breach chance).
- **Tests now build their own database** (`monitor_test`) on every run, so whatever is approved or added in the app can't change a test result.

**Results:** each firm's biggest risk was a handful of large class actions. Advance rates moved the borrowing base most but never the breach chance; win chances and correlation drove the risk.

### Track B: A more accurate borrowing base

**Goal:** Count collateral the way a litigation lender would. The rules and their numbers were written in [docs/borrowing_base_plan.md](borrowing_base_plan.md) before any firm's figures were worked out.

**Done** ([docs/borrowing_base.md](borrowing_base.md))
- **Net fees:** a case counts at the fee the firm keeps: the projected fee × its share after referral or co-counsel splits × (1 − the MDL common-benefit assessment, 20% of the fee by default). New `cases.fee_share` field and `mdl_assessments` table.
- **A 25% per-MDL cap,** beside the per-case, per-state and per-type caps, in the borrowing base and inside every simulated future.
- **Maturity:** each loan has a maturity date, and a case counts only for the value expected to arrive by then. The tests fix the as-of date (`MONITOR_AS_OF`), because value now depends on the day.

**Results**
- **Net fees cut each demo borrowing base by about 30%,** almost all of it from referral and co-counsel shares. That is the kind of overstatement a lender's field exam exists to catch. The demo loans were resized by a stated rule, disclosed in a dated addendum, as a lender would have sized them on net fees.
- **The MDL cap doesn't bind** for the demo firms (the largest MDL is under 7% of any firm's value); it is a safeguard, and the tests prove it on a concentrated portfolio.
- **Maturity mismatch:** with loans maturing in two to three years, Bravo, mostly mass torts, loses about half its value to cases expected after its loan is due. It now fails every check, Alpha is $69,517 over its base, and Charlie stays clear.

**Testing:** 633 passing tests.

**Next:** what-if screening, which shows a prospective case's effect on the borrowing base, concentration and covenants without saving it.

### Track D: What-if screening

**Goal:** Answer a lender's everyday question: if we fund this case, what happens to the loan?

**Done** ([docs/screening.md](screening.md))
- `POST /firms/{id}/screen` takes a prospective case (type, stage, filing date, state, projected fee, fee share, MDL) and an optional amount to lend against it. The firm's rules run twice, once without the case and once with it, and nothing is saved.
- **Back come:** the case's own value and its range ($0 if it loses, or its value if it recovers); the loan before and after (borrowing base, available credit, coverage, cushion, covenant status, simulated breach chance); the concentration shares it touches against their caps; and plain-sentence flags.
- **Common random numbers:** the new case is simulated after every existing case, so the cases already held see exactly the same 10,000 futures in both runs, and any change in breach chance comes from the new case alone.
- **A What if sub-tab** on each firm page with the form and the results.

**Results:** a case can add more counted value than it is worth, because the caps are shares of the total and a bigger total loosens them (a $124k case adds $168k to Alpha), or much less, when it is too big for the single-case cap (a $592k class action adds $207k). For Bravo, a strong new case lowers the breach chance from 83% to 78% but leaves the loan $840k over its base: one case can't fix a maturity mismatch.

**Testing:** 653 passing tests.

### Track B: Assumption ranges, the synthetic firm study and the model study report

**Goal:** Find out how much risk comes from the assumptions themselves being wrong, and which features of a portfolio drive its risk across many firms, not just the three demo firms.

**Done** ([docs/assumption_ranges.md](assumption_ranges.md), [docs/firm_study.md](firm_study.md), each with a plan committed first)
- **Assumption ranges:** each simulated future draws its own win chance per case type and stage (a Beta distribution, κ = 10 from the recalibration backtest) and a duration multiplier (σ = 0.5), shared by every case in the cell. They come from a separate random stream, so each case's luck is unchanged. `GET /firms/{id}/simulation?ranges=true`, a Risk-tab toggle, and a with-ranges breach chance on every screening result.
- **300 synthetic firms** varying in size, case mix, state concentration, maturity and utilization, each with a loan sized on its borrowing base (`python -m app.firm_study`, 88 seconds). Every feature is compared with every result using Spearman correlations and a standardized regression, with 2,000-resample bootstrap ranges. Results are committed in `docs/firm_study/`, and a test rebuilds firms from the code to prove the committed file matches.
- **Model study PDF** (`cd api && python -m app.model_study_pdf`, or **Export model study PDF** on the Assumptions tab, `GET /model-study/report.pdf`): four question cards, the demo firms under assumption ranges, the 300-firm drivers with a scatter and a coefficient chart, the plan's expectations checked, and a glossary.

**Results**
- **Lumpiness is the risk:** 84% of firms whose largest case is 20% or more of value would get a warning, against none under 10%. Class actions matter because they are the biggest single fees; holding the largest case and size fixed, class-action share adds nothing clear. Slow portfolios are riskier.
- **The lending rules absorb some risks:** with loans sized on the borrowing base, maturity has no clear effect and state concentration lowers breach risk, because both shrink the loan instead.
- **Assumption ranges widen outcomes,** but only errors shared across many cases matter. They pull likely breaches toward 50% (Bravo 83% → 57%; all 7 firms above 50% fall) and push unlikely ones up (16 of 300 firms cross the 5% warning line).

**Testing:** 697 passing tests.

### Track C: Per-case view

**Goal:** For any case, show why it is worth what it is and how much the firm's loan leans on it.

**Done** ([docs/per_case_view.md](per_case_view.md))
- `GET /firms/{id}/cases/{case_id}/explain`: the present value built up one multiplication at a time (projected fee → firm's share → MDL assessment → recovery chance → timing discount → paid before maturity), the case's rank and share, and the loan with the case and with it recovering nothing: borrowing base, counted value, coverage, P10 and breach chance. The case keeps its place with a fee of zero, so the other cases keep their simulated futures and the difference is this case alone.
- An **Explain** button beside **Compare** on the Largest cases and Oldest cases tables, opening the panel above the table. The case tables now carry each case's id.

**Result:** losing Alpha's largest case would raise its breach chance from 19.7% to 28.2%; a typical mass tort moves it by about a tenth of a point.

**Testing:** 709 passing tests.

### Security step 1: local only, secrets out of Git

**Goal:** Protect real case data before any arrives ([docs/security_plan.md](security_plan.md)).

**Done**
- Postgres and the API are published on 127.0.0.1 only, so nothing else on the network can connect.
- The database password moved from the code to an ignored `.env` file (`.env.example` shows the format). Compose refuses to start without one, and `app/settings.py` builds the URL with no default password.
- `data/private/` is the only place for real files and is ignored by Git. A pre-commit hook refuses to commit `.env` files or private files.
- `test_security_basics.py` fails on a public port, a password in tracked code, or a tracked secret or private file, and runs the real hook in a throwaway repo.

**Testing:** 719 passing tests.

### Security step 2: sign-in and per-firm isolation

**Goal:** Let other people sign in and enter their own (pseudonymized) firms without seeing anyone else's ([docs/security_plan.md](security_plan.md)).

**Done**
- **Accounts** created by the admin (`python -m app.users create`), with passwords stored only as scrypt hashes, and two roles: admin and analyst.
- **Signed, expiring tokens** (8 hours, HMAC-SHA256 with `AUTH_SECRET`) on every endpoint except `/health`, `/auth/login` and the docs. A new password cancels old tokens, a disabled account is refused at once, and five failed sign-ins mean a wait.
- **Per-firm isolation:** each firm records who entered it. Analysts see their own firms and the demo firms, change only their own, and get 404 for anyone else's, the same answer as a firm that doesn't exist. Lists and reports that cover several firms include only what that user may see. Approving assumptions and the MDL Refresh are admin-only.
- **Dashboard:** a sign-in screen, the user and role in the header with Sign out, demo firms marked read-only, admin-only controls hidden, and PDF exports that carry the token.
- **Tests:** a walk over every route proving each needs a sign-in, plus isolation, read-only demo firms, admin-only actions, expired and forged tokens, the sign-in limit, and the account command.

**Testing:** 745 passing tests.

### Security step 3: audit log and deletion

**Done** ([docs/security_plan.md](security_plan.md))
- **Audit log:** every request that names a firm (allowed or denied), every sign-in (never the password) and every purge, written and committed at once on its own connection. `python -m app.audit`, or `GET /audit` for the admin.
- **Purge:** `python -m app.firm_purge <id> --yes` deletes everything held for a firm in one transaction and logs it. A dry run comes first, and demo firms are refused.
- **A clearer lockout message** after five failed sign-ins.

**Testing:** 753 passing tests.

### CSV import, step 1: the checker

**Goal:** Let a firm load its cases from a spreadsheet, without ever taking in identifying information ([docs/case_import.md](case_import.md)).

**Done**
- `app/case_import.py` checks a CSV and saves nothing. Only the template's columns are accepted, with flexible header spelling. Columns that look like client names, docket numbers or other identifying data are refused by name, and so are cells that look like docket numbers, emails, phone numbers or SSNs, wherever they appear.
- A firm's own wording is understood ("Personal Injury", "Mediation", "$150,000", "66.67%", 3/15/2024), and its own stage names can be mapped.
- Every problem is reported with its line and column. Duplicate references are errors; possible duplicates and stale cases are warnings.
- A template: `docs/case_import_template.csv`.

**Testing:** 776 passing tests.

### CSV import, step 2: the API

**Done** ([docs/case_import.md](case_import.md))
- `POST /firms/{id}/import` checks a file first and saves only with `"save": true` and no errors, every row or none. The reply holds every error and warning, how each header was read, and a 20-row preview.
- Cases gain `reference` (the firm's own code, unique within the firm, ignoring capitalization) and `stage_date`, through a migration.
- `GET /import/template.csv`. Each saved import is recorded in the audit log, and only a firm's owner (or the admin) can import into it.

**Testing:** 785 passing tests.
