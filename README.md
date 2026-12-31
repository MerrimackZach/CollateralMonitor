# CollateralMonitor

[![CI](https://github.com/MerrimackZach/CollateralMonitor/actions/workflows/ci.yml/badge.svg)](https://github.com/MerrimackZach/CollateralMonitor/actions/workflows/ci.yml)

A collateral monitor for litigation finance. A lender advances money to a law firm against the firm's portfolio of contingency-fee cases; this app values those cases, works out how much the firm can borrow against them, checks the loan's rules, and simulates how the portfolio could play out.

> **Synthetic data only.** Every firm, case and number is generated, apart from public federal court records used to test the assumptions. It is a portfolio project, not affiliated with any lender, and nothing in it is investment, credit or legal advice.

**Short on time?** The [10-minute overview](docs/overview.md) covers the essentials. This README is the full guide: **the finance → the math → the code**, then how it was checked, what it found, and how to run it.

![Dashboard: covenant status, portfolio overview and simulated outcomes](docs/images/dashboard.png)

| Concentration against the loan's caps | One-page PDF summary |
|---|---|
| ![Concentration panel](docs/images/concentration.png) | ![PDF summary](docs/images/pdf-summary.png) |

## Contents

1. [The finance](#1-the-finance)
2. [What the app does](#2-what-the-app-does)
3. [The math](#3-the-math)
4. [The code](#4-the-code)
5. [How it was checked](#5-how-it-was-checked)
6. [What it found](#6-what-it-found)
7. [Security and real data](#7-security-and-real-data)
8. [Running it](#8-running-it)
9. [Documentation map](#9-documentation-map)

---

## 1. The finance

A law firm that takes cases on **contingency** is paid only when a case wins or settles, usually a share of the recovery. It can wait years for those fees while paying staff and experts the whole time. A **litigation finance** lender advances it money now. The collateral is the firm's portfolio of cases: fees that may or may not arrive, at times nobody knows.

| Term | Meaning |
|---|---|
| **Projected fee** | The whole contingency fee a case would earn if it recovers. |
| **Net fee** | What the firm keeps: the projected fee after referral or co-counsel splits and, for MDL cases, the common-benefit assessment. |
| **MDL** | Multidistrict litigation: thousands of similar federal cases (a product injury, say) grouped before one judge. They tend to win or lose together. |
| **Present value** | What a future, uncertain fee is worth today, allowing for the chance it never comes and the wait if it does. |
| **Advance rate** | The share of a case's value the lender will lend against (30% for a mass tort here). |
| **Concentration caps** | Limits so that no single case, state, MDL or case type counts for too much of the collateral. |
| **Borrowing base** | The most the firm may borrow: counted collateral × advance rates. |
| **Commitment** | The size of the credit line; **outstanding** is how much has been drawn. |
| **Covenants** | The loan's rules. Here: counted collateral must be at least **1.50×** the loan (the **coverage ratio**), and the loan may not exceed the borrowing base. |
| **Maturity** | When the loan must be repaid. Fees arriving after it can't repay it. |
| **P10 / P50 / P90** | Simulated outcomes: 10% of futures end below the P10 (bad but plausible), half below the P50. |

The lender's questions are: what is the portfolio worth, how much can be lent against it, is the loan inside its rules, and what could push it outside them? The rest of this guide answers them.

## 2. What the app does

**For each firm**, a page with a covenant badge, five key figures and eight tabs:

| Tab | What it shows |
|---|---|
| **Summary** | The four covenant checks with the cushion before each fails, and a safe / middle / aggressive lending range. |
| **Risk** | Present value by case type, and 10,000 simulated futures: the outcome distribution, P10/P50/P90, and the chance of a shortfall or a covenant breach. Toggles change how strongly cases move together, and whether the assumptions themselves are treated as uncertain. |
| **Stress** | Seven named scenarios (the largest case loses, every mass tort loses, everything pays two years late...) and tornado charts showing which assumption moves the answer most. |
| **What if** | Screening: enter a case the firm might fund, and how much would be lent against it, and see what it does to the borrowing base, the caps, the covenants and the breach chance. Nothing is saved. |
| **Concentration** | Value by state, MDL and case type against the caps, and the largest cases. **Explain** on a case builds its value step by step and shows how much the loan leans on it. **Compare** finds similar public court cases. |
| **Aging** | How long cases have been open, by stage, and the oldest cases. |
| **Key dates** | Trials, mediations, settlement conferences, hearings and deadlines per case, soonest first, flagged when coming up or passed, with each case's share of value so a trial on a big case stands out. |
| **Import** | Load a firm's cases from a spreadsheet, checked line by line before anything is saved. |

Each firm also gets a **one-page PDF summary** ([Alpha](docs/samples/demo-firm-alpha.pdf), [Bravo](docs/samples/demo-firm-bravo.pdf), [Charlie](docs/samples/demo-firm-charlie.pdf)).

**Across firms:**
- **Public data:** the model's assumptions tested against federal court records, with a PDF report, and a form to compare any case with the public cases most like it.
- **MDL tracker:** the momentum of the large MDLs and each firm's exposure to them, with a live refresh from the court reports.
- **Assumptions:** propose a change by typing new recovery chances or timing, or take one from the court-data recalibration; every firm's before and after is shown, and it applies only when an admin approves it (maker–checker).
- **The model study PDF.**

**Accounts:** sign-in, with an admin and analysts. Each analyst sees only their own firms plus three read-only demo firms (Alpha, Bravo and Charlie).

## 3. The math

Every rule and number lives in [docs/assumptions.md](docs/assumptions.md). This section explains how the pieces fit together.

### 3.1 Valuing one case

A case is worth what the firm keeps if it wins, times the chance it wins, discounted for the wait:

```
net fee        = projected fee × firm's share × (1 − MDL common-benefit share)
expected fee   = net fee × P(recovery)
present value  = expected fee × discount for timing × share paid before maturity
```

- **P(recovery)** and the **expected years to resolution** come from a table by case type and stage. For example, a personal-injury case in discovery recovers 75% of the time and takes about 1.2 years. A later version of the assumptions, approved after the court-data work, replaced some of these.
- **Timing** isn't a single date. Each case has a **timing curve**: the share of cases like it still open after each month. The default is a lognormal curve around the table's mean, with σ = 0.5, and the approved version uses curves measured from court data. Discounting at 12% a year then averages over every month the case might end in.
- **Maturity:** only the part of the curve before the loan's maturity counts. A fee expected after the loan is due can't repay it.

Worked example, Alpha's largest case:

| Step | × | Value |
|---|---|---|
| Projected fee | | $4,383,002 |
| Firm's share (co-counsel split) | 40% | $1,753,201 |
| Recovery chance (class action, discovery) | 60% | $1,051,921 |
| Discount for timing (about 2.5 years at 12%) | 0.753 | $792,388 |
| Paid before the loan matures | 0.655 | **$519,196** |

### 3.2 The borrowing base

The caps are shares of the firm's total present value, applied in this order:

1. **Single case:** no case counts above 10% of the total.
2. **State:** if a state's cases add up to more than 25%, every case in it is scaled down by the same percentage.
3. **MDL:** the same for any MDL above 25%.
4. **Case type:** each type is counted at no more than 60% of the total, then multiplied by its advance rate (mass tort 30%, class action 35%, personal injury 45%).

```
borrowing base   = Σ over case types of counted value × advance rate
available credit = max(0, min(borrowing base, commitment) − outstanding)
```

One consequence, found while building screening: because the caps are shares of the total, adding a case raises every cap. So a new case can add *more* counted value than it is worth, by loosening the caps on cases already there.

### 3.3 Covenants and early warnings

```
coverage ratio = counted value ÷ outstanding        (must be at least 1.50)
deficiency     = max(0, outstanding − borrowing base) (must be zero)
```

Each firm gets four checks, and the worst one sets its badge (ok, watch or breach):
- **coverage:** breach below 1.50;
- **borrowing base:** breach if there's any deficiency;
- **cushion:** watch when counted value is less than 15% above the covenant line;
- **simulated risk:** watch when the upper end of the breach chance's 95% range reaches 5%.

### 3.4 The simulation

10,000 futures, seed 42, so every run repeats exactly.

- **Will each case win?** Cases of the same type move together through a **one-factor Gaussian copula**. In each future, a group draws one shared shock *S* and each case its own *E*, and the case wins if

  ```
  √ρ · S + √(1 − ρ) · E  <  Φ⁻¹(P(recovery))
  ```

  where ρ is the group's correlation (mass torts 0.30, class actions 0.20, personal injury 0 in the alert settings) and Φ⁻¹ is the inverse of the normal distribution. Each case still wins at its own rate on average, but within a group, wins and losses arrive together.
- **When does it pay?** A time is drawn from its timing curve and discounted. Anything after maturity counts as zero.
- **The caps in every future.** The concentration caps are recomputed inside each simulated future, which is done in `engine/scenario_caps.py`. That makes the **breach chance exact**. The first version tested coverage before the caps, which gave only a lower bound.
- **How sure is each figure?** Every simulated probability carries a 95% range, a **Wilson interval**, which stays sensible near 0% and 100%. A convergence study ([docs/convergence.md](docs/convergence.md)) shows how the figures settle as scenarios grow from 1,000 to 100,000.

### 3.5 When the assumptions themselves are uncertain

With **assumption ranges** on, each future first draws its own table values, then the cases:
- **Win chances:** each case type × stage cell draws a win chance from **Beta(p·κ, (1−p)·κ)**, which averages to the table's *p*. κ = 10 treats the table as resting on about 10 cases of evidence, the weight the recalibration backtest chose.
- **Timing:** each cell draws one multiplier, **exp(σZ − σ²/2)** with σ = 0.5, which averages to 1.
- **Shared within a cell:** every case in a cell uses the same draw, because if the table is wrong, it's wrong for all of them.
- **Same luck:** the draws come from a separate random stream, so each case's own luck is unchanged ([docs/assumption_ranges.md](docs/assumption_ranges.md)).

### 3.6 Stress tests, sensitivity, screening and the per-case view

- **Stress tests** set named cases or groups to lose, or delay everything, and recompute the caps on what's left.
- **Sensitivity** moves one input at a time (discount rate, win chances, correlation, advance rates) a notch worse and a notch better ([docs/stress_tests.md](docs/stress_tests.md)).
- **Screening** works the loan out with and without a prospective case. The **per-case view** does the same with and without an existing case, by giving that case a fee of zero.
- Both rely on **common random numbers:** the case under study is simulated after (or in place of) the others, so every other case sees exactly the same 10,000 futures, and any difference comes from that one case alone.

### 3.7 Learning from court data

- **Kaplan–Meier curves** measure how long federal cases take from the FJC Integrated Database, counting cases still open correctly. They're used both to test the model and as its new timing curves.
- **Comparable cases:** for any case, the app finds the closest public cases (same MDL, then the same kind of suit and court, loosening until 200 match) and projects time left and recovery from the case's current age.
- **Backtest:** freeze the data at an earlier date, predict, and score against what happened, using the **Brier score** (the mean squared gap between predicted chances and outcomes). A cluster bootstrap over MDLs and courts gives the ranges.
- **Credibility weighting** blends court data with the current assumption: **Z = n / (n + k)**, where *n* counts the independent groups behind a figure and *k* (chosen by the backtest) says how much evidence it takes to move it. The blend becomes a *proposed* version, applied only when a person approves it ([docs/recalibration.md](docs/recalibration.md)).

### 3.8 The 300-firm study

To find out which features of a portfolio drive its risk, the study builds 300 synthetic firms and runs each one. It compares every feature with every result two ways:
- **Spearman rank correlations,** one feature at a time;
- **a regression on standardized features,** for each feature's effect with the others held fixed.

Both come with 2,000-resample bootstrap ranges ([docs/firm_study.md](docs/firm_study.md)).

## 4. The code

### 4.1 Architecture

```mermaid
flowchart LR
    UI["React + TypeScript dashboard<br/>(Vite)"]
    subgraph compose["Docker Compose (this computer only)"]
        API["FastAPI app<br/>sign-in, REST endpoints, PDFs"]
        ENG["engine/ (pure Python)<br/>valuation, borrowing base, covenants,<br/>simulation, stress, screening"]
        DB[("PostgreSQL 16<br/>firms, cases, facilities, users,<br/>assumption versions, audit log")]
    end
    VAL["validation/<br/>court data: download, analysis,<br/>backtest, recalibration"]
    CI["GitHub Actions<br/>ruff, pytest, ESLint, build"]

    UI -->|"JSON + bearer token"| API
    API -->|"plain values in, results out"| ENG
    API -->|"SQLAlchemy, Alembic"| DB
    VAL -->|"result files, proposed versions"| API
    CI -.->|"every push"| API
```

There are three layers, and each knows as little as possible about the others:
- **`api/engine/`** is the finance, in pure Python. Plain numbers go in and results come out; it never touches the database or the web. That makes every rule testable by hand, and lets the API, the PDFs and the studies all share it.
- **`api/app/`** is the web layer. It checks who is asking, loads the data, calls the engine and returns JSON or a PDF.
- **`web/`** only displays. Every number comes from the API, so the screen, the PDF and the tests can never disagree.

### 4.2 One request, end to end

What happens when the dashboard opens a firm and asks for `GET /firms/3/covenant-status`:

1. **`web/src/api.ts`** sends the request with the sign-in token in the `Authorization` header.
2. **`app/main.py`** routes it, after two checks run first, for every protected endpoint:
   - **`auth.current_user`** verifies the token's signature and expiry, and that the account is still active with the same password;
   - **`auth.check_firm_access`** checks that this user may see firm 3. If not, it answers 404, and either way it writes an entry to the audit log.
3. **`app/analytics.py`** loads the firm's cases (`services.load_case_inputs`, which applies the firm's fee shares, MDL assessments and maturity) and the loan's terms (`services.load_facility_terms`), and picks the assumption version in force (`assumptions.current_model`).
4. **The engine:**
   - `valuation.value_portfolio` gives every case's present value;
   - `borrowing_base.compute_borrowing_base` applies the caps and the advance rates;
   - `covenants.check_covenants` tests coverage and the borrowing base;
   - `simulation.simulate_portfolio` runs the 10,000 futures with the caps inside each one;
   - `monitoring.covenant_status` turns all of that into the four checks and the badge.
5. **`app/schemas.py`** shapes the reply. The dashboard draws the badge, the key figures and the Summary checks from that one response.

### 4.3 Repository layout

```
api/
  engine/       the finance: pure functions, no I/O
  app/          FastAPI: endpoints, database models, sign-in, PDFs, command-line tools
  migrations/   Alembic database migrations
  tests/        824 tests: engine, API, PDFs, security, studies
validation/     court data: download, extraction, analyses, backtest, recalibration
web/src/        React + TypeScript dashboard
docs/           assumptions, plans and results of every study, reports, the build log
.githooks/      the pre-commit hook that blocks secrets and real data
```

### 4.4 The engine (`api/engine/`)

| Module | What it does |
|---|---|
| `inputs.py` | `CaseInput`, the plain description of a case, and its net fee. |
| `transition.py` | The stage model: a case's recovery chance and expected years, behind a `TransitionModel` interface so another model can be swapped in. |
| `curves.py` | Timing curves (the share still open each month), lognormal or measured, and discounting with a maturity cut-off. |
| `valuation.py` | Expected fee and present value, case by case and for the portfolio. |
| `borrowing_base.py` | The caps and advance rates (section 3.2). |
| `covenants.py` | The coverage ratio and the deficiency. |
| `monitoring.py` | The four checks, the cushion and the ok / watch / breach badge. |
| `simulation.py` | The Monte Carlo: copula correlation, timing draws, assumption ranges, P10/P50/P90, shortfall and breach chances. |
| `scenario_caps.py` | The caps applied inside every simulated future, for the exact breach chance. |
| `uncertainty.py` | The Wilson 95% range for simulated probabilities. |
| `convergence.py` | How results settle as the number of scenarios grows. |
| `stress.py` | The seven deterministic stress scenarios. |
| `sensitivity.py` | One-at-a-time sensitivity, for the tornado charts. |
| `screening.py` | What a prospective case would do to the loan. |
| `case_explain.py` | One case's value, step by step, and the loan with and without it. |
| `comparables.py` | The public cases most like a case, with Kaplan–Meier projections. |
| `public_scenarios.py` | The firms re-valued under public-data what-ifs. |
| `assumptions.py` | Assumption versions as plain data. |
| `review.py` | A proposed version's before and after for one firm, split into discounting, timing and recovery. |
| `lending_range.py` | The safe, middle and aggressive assumption sets. |
| `firm_analysis.py` | Ranks, Spearman, standardized regression and the bootstrap, for the 300-firm study. |

### 4.5 The API (`api/app/`)

| Area | Modules |
|---|---|
| **Setup** | `main.py` (the app and its routes), `dashboard.py` (serves the built dashboard, for sharing), `settings.py` (reads `.env`; no default secrets), `database.py`, `deps.py`, `models.py` (the 11 tables), `schemas.py` and `write_schemas.py` (reply and request shapes, with validation) |
| **Data glue** | `services.py` (database rows to engine inputs), `assumptions.py` (versions in the database: propose, approve, reject, the version in force) |
| **Firm endpoints** | `analytics.py` (valuation, borrowing base, covenant status, simulation), `concentration.py`, `aging.py`, `lending_range.py`, `stress_routes.py`, `sensitivity_routes.py`, `screening_routes.py`, `cases.py` (cases, and Explain), `key_dates.py` (trials, mediations and deadlines), `writes.py` (create firms, change loans) |
| **Import** | `case_import.py` (the CSV checker), `import_routes.py` (check, then save every row or none) |
| **Public data** | `public_data_routes.py`, `compare_routes.py`, `mdl_tracker_routes.py`, `pipeline.py` and `pipeline_routes.py` (the live refresh of court reports) |
| **Assumptions** | `assumption_routes.py`, `proposal_review.py` |
| **Security** | `security.py` (scrypt hashes, signed tokens, the sign-in limit), `auth.py` (sign-in, roles, per-firm access), `audit.py` and `audit_routes.py` (the audit log), `users.py` (accounts), `firm_purge.py` (delete a firm's data) |
| **Reports** | `report.py` and `report_pdf.py` (the firm PDF), `public_data_content.py`, `public_data_charts.py` and `public_data_pdf.py`, `model_study_content.py`, `model_study_pdf.py` and `model_study_routes.py` |
| **Data and studies** | `synthetic.py` (the case generator), `seed.py` (the demo firms), `firm_study.py` (the 300 firms), and printed summaries (`value_report.py`, `borrowing_report.py`, `simulation_report.py`, `convergence_report.py`, `exact_covenant_report.py`, `public_data_report.py`) |

**The database's 11 tables:**
- `firms`, `facilities` (loans), `cases`, `advance_rates`, `concentration_limits` and `valuations` hold the portfolios;
- `mdl_assessments` holds each MDL's common-benefit share;
- `assumption_versions` keeps every set of assumptions, with who decided, when and why;
- `case_dates` holds each case's key dates;
- `users` and `audit_events` cover sign-in and the audit log.

### 4.6 The dashboard (`web/src/`)

| Area | Components |
|---|---|
| **Shell** | `App.tsx` (sign-in gate, tabs, firm picker), `api.ts` (every request, the token, downloads), `session.ts` (who is signed in), `types.ts`, `format.ts`, `useFirmData.ts` |
| **Sign-in and firms** | `SignIn`, `NewFirm`, `DownloadButton` |
| **A firm** | `FirmPanel` (the header and sub-tabs), `KeyFigures`, `CovenantAlerts`, `LendingRange`, `Overview`, `Simulation`, `Histogram`, `RangeBars`, `StressTab`, `Tornado`, `ScreenTab`, `Concentration`, `ShareBars`, `Aging`, `CaseExplain`, `KeyDates` (the tab and the Summary box), `ImportTab` |
| **Across firms** | `PublicData`, `PublicCharts`, `CompareCase`, `MdlTracker`, `DataRing` (data freshness and refresh), `AssumptionsPage`, `ProposeChange` (the edit grid) |
| **Small pieces** | `SubTabs`, `StatCard`, `StatusBadge`, `UpdateNote` |

### 4.7 The court-data pipeline (`validation/`)

| Step | Scripts |
|---|---|
| **Get the data** | `download.py` (25 public files, each with a SHA-256 fingerprint), `extract_idb.py` (a slim copy with no party names), `district_names.py`, `jpml_parse.py` (the MDL reports) |
| **Test the assumptions** | `compare_assumptions.py`, `compare_part2.py`, `stages_recovery.py`, `sensitivity.py`, `drivers.py` (Cox models of what drives speed), `mdl_profiles.py`, `case_studies.py`, `idb_analysis.py` |
| **Comparable cases and MDLs** | `export_public_cases.py`, `mdl_momentum.py` |
| **Backtest and recalibration** | `backtest_scoring.py`, `backtest_predictors.py`, `backtest.py`, `backtest_report.py`, `public_curves.py`, `recalibration_backtest.py`, `recalibration_proposal.py`, `public_ranges.py` |

## 5. How it was checked

- **824 automated tests,** run by GitHub Actions on every push, together with ruff, ESLint and the dashboard build. Each run builds its own test database, so nothing the app's users do can change a test result. Every engine module was checked against examples worked by hand.
- **Property-based tests** (Hypothesis) check rules that must always hold, on hundreds of random portfolios: credit is never negative, counted value never exceeds present value, and case order never changes the answer.
- **Mutation checks:** I deliberately broke each new piece of logic and confirmed a test failed. A break that still passed meant a missing test, and I wrote it.
- **Plans before results.** Every study committed its method and pass marks to Git before any results existed, with dated addenda for every later change:
  - the public-data validation;
  - the backtest;
  - recalibration;
  - the borrowing-base changes;
  - assumption ranges;
  - the 300-firm study.
- **Against reality:** the pipeline rebuilds the courts' own published duration table exactly (355,243 cases, 15.6-month median), proving it reads the data correctly before the data is used to judge the model.
- **Reproducible:** fixed seeds, a test that rebuilds study firms from the code and checks them against the committed results, and a clean-clone check that follows only this README.

## 6. What it found

1. **Maturity mismatch is the biggest risk in the demo book.** Counting only fees expected before the loan matures, Bravo, which is mostly slow mass torts on a two-year loan, loses about half its collateral and fails every covenant check, with an 83% simulated breach chance ([docs/borrowing_base.md](docs/borrowing_base.md)).
2. **Lumpiness drives risk.** Across 300 firms, 84% of those whose largest case is 20% or more of value would be warned, against none under 10%. Losing Alpha's largest case alone would raise its breach chance from 19.7% to 28.2% ([docs/firm_study.md](docs/firm_study.md), [docs/per_case_view.md](docs/per_case_view.md)).
3. **Class actions matter because they're big.** Once the largest case and firm size are accounted for, class-action share adds nothing clear.
4. **The lending rules absorb what they count.** When loans are sized on the borrowing base, maturity and state concentration shrink the loan instead of raising breach risk.
5. **The stage model's timing was badly off.** It predicted 5.0% of open cases would end within 12 months; 46.9% did. Comparable cases beat a simple benchmark; the stage model only tied it ([docs/backtest.md](docs/backtest.md)). That finding led to the recalibration.
6. **Uncertain assumptions push outcomes to the extremes.** Treating the table as uncertain widened outcomes by 14–23%, made unlikely breaches likelier, and Bravo's near-certain one less certain. Only errors shared across many cases matter ([docs/assumption_ranges.md](docs/assumption_ranges.md)).

## 7. Security and real data

Built before any real case data is loaded ([docs/security_plan.md](docs/security_plan.md)):

- **Local only:** Postgres and the API listen on 127.0.0.1, so nothing else on the network can connect.
- **No secrets in the code:** the database password and the token-signing key live in `.env`, which Git ignores. The app refuses to start without them. A pre-commit hook and tests stop `.env` files and anything in `data/private/` from reaching Git.
- **Sign-in:**
  - passwords are stored only as scrypt hashes;
  - signed tokens expire after 8 hours;
  - a new password cancels old tokens;
  - five failed attempts pause sign-in;
  - a test checks that all 44 protected endpoints refuse requests without a token.
- **Isolation:** analysts see their own firms plus the read-only demo firms. Anyone else's firm answers 404, exactly like a firm that doesn't exist. Approving assumptions is admin-only.
- **Audit log:** every firm read or change (allowed or denied), every sign-in and every deletion.
- **Import checks:** columns like client names or docket numbers are refused by name, and docket numbers, emails, phone numbers and SSNs are refused in any cell ([docs/case_import.md](docs/case_import.md)).
- **Deletion:** one command removes everything held for a firm.
- **Sharing:** a Cloudflare tunnel, with an email check in front of the sign-in, lets an invited visitor use the app running on your Mac; nothing is hosted anywhere else ([docs/sharing.md](docs/sharing.md)).

## 8. Running it

You need Docker Desktop, Python 3.11 and Node.js 22.12 or newer.

```bash
git clone https://github.com/MerrimackZach/CollateralMonitor.git
cd CollateralMonitor
cp .env.example .env                 # then set POSTGRES_PASSWORD and AUTH_SECRET (the file says how)
git config core.hooksPath .githooks  # turn on the hook that blocks secrets and real data
docker compose up -d --build         # Postgres + API; migrations run on start
docker compose exec api python -m app.seed                                       # the three demo firms
docker compose exec api python -m app.users create you@example.com --role admin  # your sign-in
cd web && npm ci && npm run dev      # dashboard at http://localhost:5173
```

The API documents itself at http://localhost:8000/docs.

**Tests:**
```bash
cd api && python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt && cd ..
python -m pytest                     # 824 tests; Postgres must be running
ruff check api validation
```

**Everyday commands** (run with `docker compose exec api python -m ...`):

| Command | What it does |
|---|---|
| `app.users create EMAIL [--role admin]` | Make an account (asks for the password twice). Also `list`, `disable`, `enable`, `set-password`. |
| `app.audit [--firm ID] [--user EMAIL]` | Read the audit log. |
| `app.key_dates demo` | Add sample key dates to the demo firms, relative to today. |
| `app.firm_purge ID [--yes]` | Delete everything for a firm (a dry run without `--yes`). |
| `app.firm_study` | Rerun the 300-firm study (about 90 seconds). |
| `app.model_study_pdf`, `app.public_data_pdf` | Regenerate the reports in `docs/`. |

**Sharing it with someone outside your network:** build the dashboard and open a tunnel ([docs/sharing.md](docs/sharing.md)).

**Adding a firm's own cases:** click **+ New firm** on the Portfolios tab, then use the firm's **Import** tab with a CSV ([template](docs/case_import_template.csv)).

## 9. Documentation map

| | |
|---|---|
| **Start here** | [overview.md](docs/overview.md) (10 minutes), [assumptions.md](docs/assumptions.md) (every rule and number) |
| **The model** | [borrowing_base.md](docs/borrowing_base.md) and its [plan](docs/borrowing_base_plan.md), [exact_covenant.md](docs/exact_covenant.md), [convergence.md](docs/convergence.md), [stress_tests.md](docs/stress_tests.md), [assumption_ranges.md](docs/assumption_ranges.md) and its [plan](docs/assumption_ranges_plan.md) |
| **Court data** | [data_sources.md](docs/data_sources.md), validation [plan](docs/public_data_validation_plan.md) and [results](docs/public_data_validation.md), [part 2 plan](docs/public_data_validation_plan_2.md) and [results](docs/public_data_validation_2.md), [sensitivity](docs/public_data_sensitivity.md), [drivers](docs/public_data_drivers.md), [MDLs](docs/public_data_mdls.md), [re-valuation](docs/public_data_revaluation.md), [case studies](docs/case_studies.md) |
| **Learning from it** | [backtest plan](docs/backtest_plan.md) and [results](docs/backtest.md), [recalibration plan](docs/recalibration_plan.md) and [results](docs/recalibration.md), [MDL tracker plan](docs/mdl_tracker_plan.md) |
| **Features** | [screening.md](docs/screening.md), [per_case_view.md](docs/per_case_view.md), [case_import.md](docs/case_import.md), [security_plan.md](docs/security_plan.md), [sharing.md](docs/sharing.md), [editable_assumptions.md](docs/editable_assumptions.md), [key_dates.md](docs/key_dates.md) |
| **Studies** | [firm_study.md](docs/firm_study.md) and its [plan](docs/firm_study_plan.md) |
| **Reports** | [model study](docs/model_study_report.pdf), [public data](docs/public_data_report.pdf), [sample firm PDFs](docs/samples/) |
| **History** | [build_log.md](docs/build_log.md): the day-by-day record of what was built, what it showed, and why each decision was made |
