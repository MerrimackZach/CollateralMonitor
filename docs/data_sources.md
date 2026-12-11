# Public data sources (Track B)

Track B checks the model's made-up assumptions (how long cases take, how they end) against public federal court records. This page lists every source, what it holds, how we use it and the terms that apply. The download script (`validation/download.py`, next step) fetches exactly these files and records when each one was downloaded.

## The caveat that applies to everything here

Public court data covers **every** federal case. A litigation lender funds only cases it has already judged strong, and contingency fees are never public. So public figures are a reference range, not a target: a funded portfolio should resolve somewhat more favorably than "all cases," and we say so in every write-up. Public data also covers **federal** courts only; much personal-injury work happens in state courts, which these sources do not include.

## Sources

### 1. FJC Integrated Database (IDB), civil cases

- **What it is:** a case-by-case record of federal civil cases, reported by the courts to the Administrative Office of the U.S. Courts and published by the Federal Judicial Center (the judiciary's research agency). Each row is one case, with its court, filing date, termination date, nature of suit (the case category), how it ended, and whether it was filed as a class action.
- **Page:** https://www.fjc.gov/research/idb (civil files: https://www.fjc.gov/node/13146)
- **Files we use:**
  - `cv22to26.zip`: the five-year file, fiscal years 2022 to 2026, including cases still pending on September 30, 2026. A SAS dataset (`cv22to26.sas7bdat`, about 550 MB unzipped) inside a ZIP; pandas reads this format directly with `pd.read_sas`. This is the default download: big enough for solid statistics, small enough for a laptop.
  - `cv88on_0.zip`: the cumulative file, 1988 onward. Optional (`--full`), for long-run trends; it is much larger.
  - The civil codebook (PDF), which explains every field and code.
- **How we use it:** median and spread of time from filing to termination, the share of cases that settle, are dismissed or reach judgment, and the share still pending after three years, broken out by case category, court and filing year. Only aggregates are published from this project; individual case rows stay on your computer.
- **Terms:** free to use and download. The files include party names, so we never commit raw rows to Git or publish them; only summary tables leave `validation/raw/`.

### 2. U.S. Courts caseload tables (uscourts.gov)

- **What they are:** official summary tables published by the Administrative Office of the U.S. Courts.
  - **Table C-5:** median months from filing to disposition for civil cases, by district and by how far the case got (no court action, before pretrial, during or after pretrial, trial).
  - **Table C-4:** civil cases terminated, by nature of suit and how they ended.
  - **Table C-12:** civil cases pending three years or more, by basis of jurisdiction and nature of suit.
- **Pages:** https://www.uscourts.gov/data-table-numbers/c-5, and the same address ending in `c-4` and `c-12`. Each table comes out for several 12-month periods a year; we use the "Judicial Business" edition for the year ending September 30, the courts' fiscal year, so all three tables cover the same period. Some editions are .xlsx and some are PDF.
- **How we use them:** as an independent check on our own IDB calculations. If our IDB medians do not roughly match C-5, our cleaning is wrong, not the courts'.
- **Terms:** U.S. government publications, free to use.

### 3. JPML pending MDL reports

- **What they are:** the Judicial Panel on Multidistrict Litigation (JPML) groups similar federal lawsuits, such as thousands of product-injury claims against one company, before a single judge. That group is an MDL. The Panel publishes, roughly monthly, a PDF listing every active MDL with its actions now pending and its total actions to date.
- **Page:** https://www.jpml.uscourts.gov (statistics section; files are named like `Pending_MDL_Dockets_By_Actions_Pending-June-1-2026.pdf`).
- **How we use them:** the two mass-tort case studies, tracking pending and total actions over time.
  - **Roundup** (glyphosate weed killer, MDL 2741, Northern District of California).
  - **Paraquat** (a herbicide, MDL 3004, Southern District of Illinois).
  - Falling "pending" while "total" levels off means cases are leaving the MDL, by settlement, dismissal or return to their home courts. That is the closest public view of how a mass tort winds down.
- **Terms:** U.S. government publications, free to use.

## Folder layout

A SHA-256 checksum is a fingerprint of a file's exact bytes. Recording it lets anyone confirm later that they analyzed the same file we did, even though the raw file is not in the repo.

## Not used, and why

- **PACER** (the courts' document system): charges per page, and we need counts and dates, not documents.
- **CourtListener / RECAP** (Free Law Project): useful for reading dockets, but the IDB already has the fields we need in one download.
- **State court data:** no national, consistent public source.
