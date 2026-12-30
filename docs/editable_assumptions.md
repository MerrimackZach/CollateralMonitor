# Editable assumptions

The model's assumptions live in dated versions ([recalibration.md](recalibration.md)): each version holds a recovery chance and an expected time for every case type and stage, and the most recently approved version is the one in force. Until now a new version could only come from the court-data recalibration script. Now a person can propose one by typing new values into cells.

## The rules

- **Maker–checker.** Anyone signed in may propose a change; only an admin may approve or reject it. The proposer's account is recorded on the version. This is the control banks use for anything that moves numbers: the person who makes a change is not the only one who checks it.
- **Nothing changes until approval.** A proposal goes through the same review as a recalibration: every firm's borrowing base before and after, and a written reason is required to approve if any firm's borrowing base would rise.
- **One proposal at a time.** Decide the waiting one (or withdraw it) before making another.
- **Measured timing stays measured.** Where a cell's timing comes from a court-data curve, its years are the curve's own average, so they can't be typed over. Its recovery chance can still change.
- **Sensible ranges.** Recovery chances from 0.01 to 0.99 and years from 0.1 to 15, with at most four decimal places. A value outside them is almost always a typo (65 for 0.65).
- **Every edit is visible.** Each changed cell records what it was before, so the review shows exactly what moved. Proposals and withdrawals are written to the audit log.
- **Withdrawing.** The proposer or an admin can withdraw a proposal nobody has decided yet. A decided version never changes.

## On the dashboard

On the **Assumptions** tab, when no proposal is waiting:

1. Press **Propose a change**. A grid shows every case type and stage with the version in force's values.
2. Type new recovery chances (as percentages: 70 for 70%) or expected years. Changed rows are highlighted, and each shows what it was. Years measured from court data are greyed out.
3. Write why, and press **Propose**. The usual review appears straight away: what changes, and every firm's figures before and after.
4. An admin approves or rejects it. Until then, the person who proposed it (or an admin) can **Withdraw** it.

## Endpoints

| Endpoint | Who | What |
|---|---|---|
| `GET /assumptions/{id}/cells` | anyone signed in | every cell of a version, with what an edit changed |
| `POST /assumptions/edits` | anyone signed in | propose a version: `{"description", "changes": [{"case_type", "stage", "probability"?, "years"?}]}` |
| `DELETE /assumptions/{id}` | the proposer or an admin | withdraw a waiting proposal |
| `POST /assumptions/{id}/approve`, `/reject` | admin | decide it, as before |

Code: `propose_edit` in `api/app/assumptions.py`, the endpoints in `api/app/assumption_routes.py`, tests in `api/tests/test_assumption_edits.py`.
