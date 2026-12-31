# Key dates

A case's value can change on a single day: a trial verdict, a mediation that settles it, a hearing that throws it out. Key dates put those days on the monitor, so a lender sees them coming instead of reading about them afterwards.

## What a key date is

Each case can have any number of dated events:

| Kind | Why a lender cares |
|---|---|
| Trial | A **binary event**: the case wins or loses in one go. On a large case, a loss can move the whole loan. |
| Mediation | The most common way cases settle. A settlement turns uncertain value into cash. |
| Settlement conference | A court-run push toward settlement. |
| Hearing | A motion (to dismiss, for summary judgment) can end a case early. |
| Deadline | Expert reports, discovery cut-offs: missed ones hurt a case. |
| Other | Anything else worth watching. |

## Status and impact

Every date gets a **status** against the as-of date:
- **past:** the date has gone by, so the case probably needs updating (did it settle? did its stage change?);
- **soon:** within 30 days;
- **later:** further out.

And every date carries its case's **share of the firm's present value**, under the assumptions in force. A case worth **5% or more** is **high impact**. The firm's summary counts high-impact cases with a date in the next 30 days.

## On the dashboard

- **Key dates tab** on each firm: every date, soonest first, with its status, whether it's high impact, its case and that case's share of value. For firms you may change, a form adds a date (cases listed largest first) and each row can be deleted.
- **Summary tab:** a "Key dates needing attention" box appears when anything is in the next 30 days or has passed, with the first few dates and a link to the full list.

## Rules

- Dates may be entered from 2 years back to 10 years ahead.
- Notes are at most 200 characters and are checked like the CSV import: anything that looks like a docket number, email, phone number or Social Security number is refused, and never echoed back.
- Dates follow the firm's access rules: analysts add and delete dates on their own firms; the demo firms are read-only to them. Every read and change is in the audit log.
- Deleting a case or purging a firm deletes its dates.

## Endpoints

| Endpoint | What |
|---|---|
| `GET /firms/{firm_id}/key-dates` | every date, soonest first, with status, share of value and the counts |
| `POST /firms/{firm_id}/cases/{case_id}/key-dates` | add one: `{"kind", "event_date", "note"?}` |
| `DELETE /firms/{firm_id}/key-dates/{date_id}` | delete one |

**Sample dates for the demo firms:** `docker compose exec api python -m app.key_dates demo` adds six dates to each demo firm, relative to today: a trial on its largest case in 12 days, a mediation, a settlement conference, a hearing, a deadline, and one hearing that has already passed. Firms that already have dates are left alone.

Code: `api/app/key_dates.py`; tests: `api/tests/test_key_dates.py`.
