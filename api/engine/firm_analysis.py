"""What drives a firm's risk (docs/firm_study_plan.md, "The analysis"). Pure numpy: rows in, tables out.

- spearman: rank correlation of one feature with one result, one feature at a time. Ranks make it
  robust: one extreme firm can't dominate, and any steady up-or-down relationship counts, not only
  a straight line.
- regression: least squares of a result on every feature at once, each feature standardized (mean 0,
  standard deviation 1), so a coefficient is "how much the result moves for a one-standard-deviation
  change in this feature, holding the others fixed", and coefficients can be compared.
- bootstrap: resample the firms with replacement many times and redo both; the middle 95% of the
  answers is the 95% range.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Effect:
    result: str
    feature: str
    spearman: float
    spearman_low: float
    spearman_high: float
    coefficient: float  # standardized regression coefficient, in the result's own units
    coefficient_low: float
    coefficient_high: float

    @property
    def drives(self) -> bool:
        """The plan's test: the regression coefficient's 95% range excludes zero."""
        return self.coefficient_low > 0 or self.coefficient_high < 0

    @property
    def verdict(self) -> str:
        if self.drives:
            return "raises" if self.coefficient > 0 else "lowers"
        strong_alone = self.spearman_low > 0 or self.spearman_high < 0
        return "explained by other features" if strong_alone else "no clear effect"


def ranks(x: np.ndarray) -> np.ndarray:
    """Ranks from 1, ties sharing their average rank (as Spearman's definition needs)."""
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    r = np.empty(len(x))
    r[order] = np.arange(1, len(x) + 1)
    values, inverse = np.unique(x, return_inverse=True)
    sums = np.bincount(inverse, weights=r)
    counts = np.bincount(inverse)
    return (sums / counts)[inverse]


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    """Pearson correlation of the ranks; 0 when either side doesn't vary."""
    rx, ry = ranks(x), ranks(y)
    if rx.std() == 0 or ry.std() == 0:
        return 0.0
    return float(np.corrcoef(rx, ry)[0, 1])


def standardized_coefficients(features: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Least squares of y on standardized features (plus an intercept); one coefficient per feature.

    A feature that doesn't vary in this sample gets coefficient 0.
    """
    X = np.asarray(features, dtype=float)
    sd = X.std(axis=0)
    varies = sd > 0
    Z = np.zeros_like(X)
    Z[:, varies] = (X[:, varies] - X[:, varies].mean(axis=0)) / sd[varies]
    design = np.column_stack([np.ones(len(y)), Z[:, varies]])
    beta, *_ = np.linalg.lstsq(design, np.asarray(y, dtype=float), rcond=None)
    out = np.zeros(X.shape[1])
    out[varies] = beta[1:]
    return out


def analyze(features: dict[str, np.ndarray], results: dict[str, np.ndarray], *, n_boot: int = 2_000,
            seed: int = 7) -> list[Effect]:
    """Every (result, feature) pair: Spearman and the regression coefficient, each with a bootstrap 95% range."""
    names = list(features)
    X = np.column_stack([features[f] for f in names])
    n = len(X)
    rng = np.random.default_rng(seed)
    samples = rng.integers(0, n, size=(n_boot, n))  # the same resamples for every result
    out = []
    for result, y in results.items():
        y = np.asarray(y, dtype=float)
        coef = standardized_coefficients(X, y)
        rho = [spearman(X[:, j], y) for j in range(len(names))]
        boot_coef = np.array([standardized_coefficients(X[s], y[s]) for s in samples])
        boot_rho = np.array([[spearman(X[s, j], y[s]) for j in range(len(names))] for s in samples])
        c_lo, c_hi = np.percentile(boot_coef, [2.5, 97.5], axis=0)
        r_lo, r_hi = np.percentile(boot_rho, [2.5, 97.5], axis=0)
        for j, feature in enumerate(names):
            out.append(Effect(result, feature, rho[j], float(r_lo[j]), float(r_hi[j]),
                              float(coef[j]), float(c_lo[j]), float(c_hi[j])))
    return out
