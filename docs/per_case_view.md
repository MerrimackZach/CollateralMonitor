# Per-case view

**Explain** on any row of a firm's *Largest cases* (Concentration tab) or *Oldest cases* (Aging tab) opens a panel answering two questions about that case. `GET /firms/{id}/cases/{case_id}/explain`; engine: `api/engine/case_explain.py`.

## 1. Why is it worth what it is?

The present value is built up one multiplication at a time, so a reader can check every step:

| Step | Multiplied by |
|---|---|
| Projected fee | (the starting point: the whole contingency fee) |
| Firm's share | its share after referral or co-counsel splits |
| MDL common-benefit assessment | 1 − the MDL's share (MDL cases only) |
| Recovery chance | the assumption table's chance for its type and stage |
| Discount for timing | its expected years to resolution at 12% a year |
| Paid before the loan matures | the part of its value expected before maturity (firms with a maturity date) |

Alpha's largest case, a class action in discovery: $4,383,002 × 40% share × 60% recovery × 0.753 timing × 0.655 before maturity = **$519,196**, 16.1% of Alpha's value.

## 2. How much does the loan lean on it?

The loan is worked out twice: with the case, and with the case recovering nothing. The case keeps its place in the list with a fee of zero, so every other case draws exactly the same 10,000 simulated futures (common random numbers, as in screening), and every difference comes from this one case. For the borrowing base, a case worth nothing is the same as no case at all.

The panel shows borrowing base, counted value, loan over base, coverage, P10 and the breach chance both ways, and how much the case adds after the caps.

**Alpha's largest case:** if it recovered nothing, the borrowing base would fall from $1,004,483 to $949,886 and the breach chance would rise from 19.7% to 28.2%, an 8.5-point rise from one case. A typical mass tort of Alpha's moves the breach chance by about a tenth of a point. That is the firm study's finding (docs/firm_study.md) seen one case at a time: lumpiness is the risk.

Figures: assumption version 1, as of 2026-12-27, the alert correlations.
