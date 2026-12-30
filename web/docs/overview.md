# CollateralMonitor: the whole project in one read

*A 10-minute tour: the problem, what the app does, how the model works, how it was checked, what it found, and the design decisions behind it. Everything here is synthetic data or public court data; nothing is investment, credit or legal advice.*

## The problem

**Litigation finance** lends money to law firms. A firm that takes cases on **contingency** is paid only when a case wins or settles, usually a share of the recovery, so it can wait years for its fees while paying staff and experts the whole time. A lender advances it money now, and the collateral is the firm's portfolio of cases: fees that may or may not arrive, at times nobody knows.

That makes the lender's everyday questions hard:

- **What is the portfolio worth?** Each case is a bet with a chance of paying and an uncertain date.
- **How much can the firm borrow against it?** The **borrowing base** is the collateral the lender will count: each case's value times an **advance rate** (say 30% for a mass tort), after **concentration caps** stop any one case, state, case type or MDL from counting for too much.
- **Is the loan still safe?** **Covenants** are the loan's rules, such as a minimum **coverage ratio** (counted collateral at least 1.5 times the loan) and never owing more than the borrowing base.
- **What could go wrong?** Which cases, outcomes or assumptions would break those rules?

CollateralMonitor answers all four, for each firm, in one place.

## What the app does

A React dashboard over a FastAPI service and a pure-Python engine, with PostgreSQL behind it.

**For each firm:**
- **Summary:** covenant status (ok, watch or breach) with the cushion before each test fails, and a safe-to-aggressive lending range.
- **Risk:** 10,000 simulated futures, with P10/P50/P90 values (the P10 is the value 1 in 10 futures falls below: bad but plausible) and the chance of a shortfall or a covenant breach. Toggles change how strongly cases move together, and whether the assumptions themselves are treated as uncertain.
- **Stress:** what happens if the largest cases lose, every mass tort loses, or everything pays two years late, plus tornado charts showing which assumption moves the answer most.
- **What if:** screening. Enter a case the firm might fund, and how much would be lent against it; see what it does to the borrowing base, the concentration shares, the covenants and the breach chance, without saving anything.
- **Concentration and Aging:** where the value sits, and how old the cases are. **Explain** on any case builds its value one multiplication at a time and shows how much the loan leans on it.
- **Import:** load a firm's cases from a spreadsheet, checked line by line before anything is saved.
- **A one-page PDF summary** for each firm.

**Across firms:** a **Public data** page that tests the model's assumptions against every federal civil case filed over five years, and compares any case with the public cases most like it; an **MDL tracker** of the large multidistrict litigations; an **Assumptions** page where proposed changes are reviewed and approved as dated versions; and a **model study** PDF.

**Accounts:** an admin and analysts, each analyst seeing only their own firms plus three read-only demo firms.

## How the model works

**1. One case.** A case is worth what the firm keeps if it wins, times the chance it wins, discounted for the wait, counting only what arrives before the loan matures:

> present value = projected fee × firm's share × (1 − MDL assessment) × recovery chance × timing discount × share paid before maturity

For example, Alpha's largest case: $4,383,002 × 40% (a co-counsel split) × 60% × 0.753 (2.5 years at 12% a year) × 0.655 (before maturity) = **$519,196**. Recovery chances and timing come from a table by case type and stage, which the court data later informed.

**2. The borrowing base.** Each case's value times its type's advance rate, then the caps, applied in order: no single case above 10% of the portfolio, no state or MDL above 25%, no case type above 60%.

**3. The covenants.** Coverage (counted collateral ÷ loan, at least 1.50) and the borrowing base test (the loan no larger than the base), each with a cushion and an early warning.

**4. The simulation.** 10,000 futures. Cases of the same type move together through a one-factor Gaussian copula: each case's luck mixes a shared shock for its group with its own. The concentration caps are applied inside every future, so the breach chance is exact rather than a lower bound. Every figure carries a 95% range, and seeds make every run repeatable.

**5. Uncertainty about the assumptions.** With assumption ranges on, each future first draws its own win chance for every case type and stage (a Beta distribution around the table value) and a timing multiplier, shared by every case in that group, before drawing each case's luck.

## How I know it's right

- **785 automated tests,** run on every push by GitHub Actions. Every engine module was checked against examples worked by hand.
- **Property-based tests** (Hypothesis) check rules that must always hold on hundreds of random portfolios: available credit is never negative; counted value never exceeds present value; case order never changes the answer.
- **Mutation checks:** I deliberately broke each new piece of logic and confirmed a test failed. A broken version that still passed meant a missing test, and I wrote it.
- **Plans before results.** Every study (public-data validation, backtest, recalibration, borrowing-base changes, assumption ranges, the 300-firm study) had its method and pass marks committed to Git before any results, with dated addenda for every later change. The results couldn't be tuned to pass.
- **Real data.** The assumptions were tested against 355,243 federal cases. The app rebuilds the courts' own published duration table exactly, which proves the data pipeline reads the files correctly.
- **A backtest.** Freeze the court data at an earlier date, predict, and score against what happened.
- **Reproducibility.** A test rebuilds firms from the code and checks them against the committed study results, and a clean clone following only the README rebuilds everything.

## What it found

1. **Maturity mismatch is the biggest single risk in the demo book.** Mass torts take years, and the loans mature in two to three. Counting only value expected before maturity, Bravo (mostly mass torts) loses about half its collateral and fails every covenant check, with an 83% simulated breach chance. The lesson for a lender: match the loan's term to how long the collateral takes to pay.
2. **Lumpiness drives risk.** Across 300 synthetic firms, the warnings cluster where a few cases decide the portfolio. 84% of firms whose largest case is 20% or more of value would be warned, against none under 10%. Losing Alpha's largest case alone would raise its breach chance from 19.7% to 28.2%.
3. **Class actions matter because they're big, not because they're class actions.** Alone, class-action share is a strong warning sign. Once the largest case and firm size are accounted for, it adds nothing clear.
4. **The lending rules absorb what they count.** When loans are sized on the borrowing base, maturity and state concentration stop showing up as breach risk: both shrink the loan instead.
5. **The stage model's timing was badly off.** It predicted 5.0% of open cases would end within 12 months; 46.9% did. Comparable public cases beat a simple benchmark on all three backtest tests, while the stage model only tied it. That finding drove the recalibration.
6. **Uncertain assumptions push outcomes to the extremes.** Treating the table values as uncertain widened every firm's outcomes by 14 to 23%. It made unlikely breaches likelier, and Bravo's near-certain breach (83% → 57%) less certain. Only errors shared across many cases matter; errors drawn case by case cancel out.

## Design decisions worth explaining

- **The engine knows nothing about the web or the database.** Plain numbers go in and results come out, so the finance can be tested by hand and reused by the API, the PDF and the studies alike.
- **The dashboard only displays.** Every calculation lives in the API, so the screen, the PDF and the tests can never disagree.
- **Common random numbers.** When screening a case, or asking "what if this case loses?", every other case keeps exactly the same simulated futures, so any difference comes from that one case and not from new random draws.
- **Changes need a person.** Recalibrated assumptions are proposed, shown with each firm's before and after, and applied only when an admin approves them, as a dated version printed on every report.
- **A firm you can't see answers 404, exactly like one that doesn't exist,** so nobody can probe which firm ids are in use. The admin-only actions answer 403.
- **The import accepts only known columns.** Strict rules are safer than trying to list everything bad. Names, docket numbers, emails, phones and SSNs are refused wherever they appear, and an error message never repeats the value it found.
- **No default secrets.** The database password and the token-signing key live only in an ignored `.env` file; the app refuses to start without them.

## Security and data handling

Built before any real data arrives ([security_plan.md](security_plan.md)):
- **Local only:** the database and API listen on this computer only.
- **Secrets:** the passwords and keys live in `.env`. A pre-commit hook and tests stop secrets or private files from reaching Git.
- **Sign-in:** passwords stored only as scrypt hashes, 8-hour signed tokens on all 38 protected endpoints (a test checks every one), and a sign-in limit.
- **Isolation:** per-firm, proven by tests that one analyst can't read another's firms.
- **An audit log** of every firm read or change, every sign-in and every deletion.
- **Deletion:** one command deletes everything for a firm on request.

## By the numbers

| | |
|---|---|
| Automated tests | 785 |
| API endpoints | 40 (38 need a sign-in) |
| Simulated futures per run | 10,000 |
| Federal cases behind the validation | 355,243 (and 417,678 in the comparable-cases file) |
| Synthetic firms in the risk study | 300 |
| Stack | Python 3.11, FastAPI, SQLAlchemy, Alembic, NumPy and SciPy, PostgreSQL 16, React and TypeScript (Vite), reportlab, Docker Compose, GitHub Actions |

## Limits, and what I'd do next

- **The demo data is synthetic,** and fees aren't public, so the model's value judgments can't be checked against real outcomes, only its timing and recovery rates.
- **The stage table treats every case of a type and stage alike.** The next step is a richer model (by court, case age or MDL), fitted on real stage dates from imported files and compared against the current one.
- **Sharing:** for outside testers, the app would need hosting with HTTPS, a managed database and a written data agreement with each firm.
- **A practitioner review:** someone who underwrites these loans should go through it and say what they'd change.

## Where to find things

- [README](../README.md): the full guide, from the finance to the math to every part of the code, and how to run it.
- [build_log.md](build_log.md): the day-by-day history.
- [assumptions.md](assumptions.md): every number the model uses.
- Studies, each with its plan: [public-data validation](public_data_validation.md), [backtest](backtest.md), [recalibration](recalibration.md), [stress tests](stress_tests.md), [borrowing base](borrowing_base.md), [assumption ranges](assumption_ranges.md), [the 300-firm study](firm_study.md).
- Features: [screening](screening.md), [per-case view](per_case_view.md), [CSV import](case_import.md), [security](security_plan.md).
- Reports: [model study](model_study_report.pdf), [public data](public_data_report.pdf), [sample firm PDFs](samples/).
