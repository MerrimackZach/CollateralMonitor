"""Timing curves: the share of cases still open 0, 1, 2, ... months from now.

Recalibration, step 2 (docs/recalibration_plan.md). A curve says how long cases take
and how much that varies in one object, so it can hold real court data, today's
lognormal assumption, or a blend of the two. Everything here is pure: numbers in,
numbers out, no files and no database.

Also here: credibility weighting, which decides how far to move from the original
assumption toward the data.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from statistics import NormalDist

import numpy as np
import pandas as pd

MONTHS = 360  # every curve runs 30 years; whatever is still open then is treated as ending then
TAIL_MONTHS = 12  # past the data, a curve keeps its average rate of these last months


@dataclass(frozen=True)
class Curve:
    """share_open[m] is the share still open m months from now. It starts at 1 and never rises."""

    share_open: tuple[float, ...]

    def __post_init__(self) -> None:
        s = np.asarray(self.share_open)
        if s.size != MONTHS + 1:
            raise ValueError(f"a curve needs {MONTHS + 1} monthly points, got {s.size}")
        if s[0] != 1 or not np.all((s >= 0) & (s <= 1)) or np.any(np.diff(s) > 1e-12):
            raise ValueError("a curve must start at 1, stay between 0 and 1, and never rise")

    def end_within(self, months: int) -> float:
        """Chance of ending in the next `months`."""
        return 1 - self.share_open[months]

    def mean_years(self) -> float:
        """Average time until a case ends: the area under the curve, month by month."""
        s = np.asarray(self.share_open)
        return float(((s[:-1] + s[1:]) / 2).sum() / 12)

    def discount_factor(self, annual_rate: float, until_months: float | None = None) -> float:
        """The present value of $1 paid when the case ends, averaged over every month it might end.

        A case ending in month m is discounted for m/12 years. Whatever is still open after
        30 years is treated as ending then. With until_months (a loan's maturity), only the
        months up to it count: a case ending later pays nothing toward the loan
        (docs/borrowing_base_plan.md, rule 2).
        """
        s = np.asarray(self.share_open)
        months = np.arange(1, MONTHS + 1)
        ends = s[:-1] - s[1:]  # share ending in each month
        later = (1 + annual_rate) ** (-months / 12)
        if until_months is None:
            return float((ends * later).sum() + s[-1] * later[-1])
        in_time = months <= until_months
        return float((ends * later * in_time).sum() + (s[-1] * later[-1] if until_months >= MONTHS else 0.0))

    def years_at(self, quantiles: np.ndarray) -> np.ndarray:
        """The time by which each given share of cases has ended (the curve read backwards).

        A quantile of 0.3 gives the moment 30% have ended, between months by straight line.
        Past 30 years, the answer is 30 years.
        """
        ended = 1 - np.asarray(self.share_open)
        q = np.asarray(quantiles, dtype=float)
        after = np.searchsorted(ended, q, side="left")  # first month by which this share has ended
        before = np.clip(after - 1, 0, MONTHS)
        inside = np.clip(after, 0, MONTHS)
        step = ended[inside] - ended[before]
        part = np.divide(q - ended[before], step, out=np.ones_like(q), where=step > 0)
        months = np.where(after == 0, 0.0, before + np.clip(part, 0, 1))
        return np.where(after > MONTHS, MONTHS, months) / 12

    def median_months(self) -> int | None:
        """The first month by which half the cases have ended; None if that takes over 30 years."""
        reached = np.flatnonzero(np.asarray(self.share_open) <= 0.5)
        return int(reached[0]) if reached.size else None


def lognormal_curve(mean_years: float, sigma: float) -> Curve:
    """Today's assumption as a curve: lognormal times with this average and spread."""
    mu = math.log(mean_years * 12) - sigma**2 / 2
    normal = NormalDist()
    return Curve((1.0, *(1 - normal.cdf((math.log(m) - mu) / sigma) for m in range(1, MONTHS + 1))))


def curve_from_data(observed: Sequence[float], tail_speed: float = 1.0) -> Curve:
    """A curve from monthly court data, continued past the last observed month.

    observed[m] is the measured share still open after m months, starting at 1. After the
    data ends, the same fraction of the remaining cases ends each month as did on average
    over the last 12 observed months. That part is an assumption. tail_speed=0.5 makes it
    half as fast, to show how much the result leans on it.
    """
    shares = [float(s) for s in observed]
    if len(shares) < TAIL_MONTHS + 1:
        raise ValueError(f"a curve needs at least {TAIL_MONTHS} months of data")
    shares = shares[: MONTHS + 1]
    last, year_before = shares[-1], shares[-1 - TAIL_MONTHS]
    stays = 0.0 if last == 0 else (last / year_before) ** (1 / TAIL_MONTHS)  # share that stays open each month
    stays = 1 - tail_speed * (1 - stays)
    tail = [last * stays**m for m in range(1, MONTHS + 2 - len(shares))]
    return Curve((*shares, *tail))


# ---------- credibility weighting ----------

def effective_groups(groups: Iterable) -> float:
    """How many equal-sized groups would hold as much independent evidence.

    (total cases)^2 / (sum of each group's cases squared). Ten equal groups give 10;
    one huge group and nine tiny ones give barely more than 1.
    """
    sizes = pd.Series(list(groups)).value_counts().to_numpy(dtype=float)
    return float(sizes.sum() ** 2 / (sizes**2).sum()) if sizes.size else 0.0


def credibility(n: float, k: float) -> float:
    """Z = n / (n + k): the weight on the data, 0 to 1. k = infinity means never move."""
    if n < 0 or k < 0:
        raise ValueError("n and k cannot be negative")
    return 0.0 if n == 0 or math.isinf(k) else n / (n + k)


def blend(public: float, original: float, z: float) -> float:
    """Z x public + (1 - Z) x original."""
    if not 0 <= z <= 1:
        raise ValueError("the weight must be between 0 and 1")
    return z * public + (1 - z) * original


def blend_curves(public: Curve, original: Curve, z: float) -> Curve:
    """The same blend, month by month."""
    return Curve(tuple(blend(p, o, z) for p, o in zip(public.share_open, original.share_open)))
