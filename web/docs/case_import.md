# Importing a firm's cases from a spreadsheet

A firm's cases can be loaded from a CSV file (Excel: *Save As → CSV UTF-8*). The file is checked first, and nothing is saved unless every row passes. This page is the format; [security_plan.md](security_plan.md) explains why it's strict. Template: [case_import_template.csv](case_import_template.csv).

## Columns

Only these columns are accepted. Header spelling is flexible ("Date Filed", "State", "Status" and "Ref" all work), and so is the order.

| Column | Required | What goes in it | Examples |
|---|---|---|---|
| case_type | yes | pi, class_action or mass_tort | `pi`, `Personal Injury`, `Mass Tort` |
| stage | yes | filed, discovery or settlement_talks, or the firm's own word for one of them | `discovery`, `Mediation`, `Depositions` |
| filed_date | yes | when the case was filed | `2024-03-15`, `3/15/2024` |
| projected_fee | yes | the whole contingency fee if it recovers, before any split | `150000`, `$150,000` |
| jurisdiction | yes | the US state, two letters | `NY` |
| reference | no | the firm's own short code for the case, never a court number | `C-0012` |
| mdl_docket | no | the MDL's number, mass torts only | `2738` |
| fee_share | no | the firm's share after referral or co-counsel splits (default 1) | `0.6667`, `66.67%` |
| stage_date | no | when the case entered its current stage | `2025-01-10` |

## What is refused, and why

The app needs no information that identifies a person or a lawsuit, so the check keeps it out:

- **Columns that look like identifying data** (client, plaintiff, defendant, name, docket, case number, caption, SSN, date of birth, address, phone, email, notes, attorney, judge) are refused by name, with the reason. **Any other unknown column** is refused too.
- **Cells that look like** a docket number (`1:23-cv-04567`, `23-cv-1234`), an email address, a phone number or a Social Security number are refused wherever they appear. The message names the line and column but never repeats the value.
- **The same reference twice,** in the file or already in the firm, is an error.

## Errors and warnings

- **Errors** block the whole import. Every one names its line (line 1 is the header) and column, and every problem in a row is reported, not just the first.
- **Warnings** don't block: the same case details twice (a duplicate?), a case still at *filed* six or more years after filing, or a case in the same stage for three or more years (is the stage up to date?).

## Firm stage names

A firm's own stage names can be mapped onto the app's three, for example *Phase 2 → discovery*. Common ones are understood without a mapping: pleadings (filed); fact discovery, expert discovery and depositions (discovery); settlement, mediation and negotiation (settlement_talks).

## On the dashboard

To start a firm of your own, press **+ New firm** beside the firm picker (use a made-up name).

Each firm you may change (your own; every firm for the admin) has an **Import** sub-tab:

1. **Download the template** if you need one, fill it in, and save it as CSV.
2. **Pick the file.** It is checked straight away; nothing is saved.
3. **Fix what it reports.** Errors are listed by line and column. If your stage names aren't recognized, a small form asks which of the app's stages each one means; choose, then **Check again**.
4. Look over the warnings and the 20-row preview, then press **Import N cases**. Every row is saved, or none. The firm's figures reload at once.

## Through the API

- `GET /import/template.csv` downloads the template.
- `POST /firms/{id}/import` with `{"csv": "<the file's text>", "stage_names": {"Phase 2": "discovery"}, "save": false}` checks the file and returns every error and warning, how each header was read, and the first 20 rows as they would be saved. Nothing is saved.
- The same call with `"save": true` saves the cases, every row or none, only if there are no errors. Saving is recorded in the audit log.
- Analysts can import only into their own firms; the demo firms are read-only. References are unique within a firm, whatever their capitalization.

## Limits

At most 5,000 cases and 2 MB per file.
