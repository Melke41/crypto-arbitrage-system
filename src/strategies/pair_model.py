"""Walk-forward log-price models for offline pairs research."""

from dataclasses import dataclass

import numpy as np
from statsmodels.tsa.stattools import adfuller, coint


@dataclass(frozen=True)
class Spread:
    beta: float
    center: float
    sigma: float

    def z(self, log_a, log_b):
        return (log_a - self.beta * log_b - self.center) / self.sigma


def spread(log_a, log_b, beta):
    residual = log_a - beta * log_b
    sigma = float(np.std(residual, ddof=1))
    if not np.isfinite(sigma) or sigma < 1e-10:
        raise ValueError("Degenerate spread")
    return Spread(float(beta), float(residual.mean()), sigma)


def integration_test(values):
    """Screen for consistency with I(1), without treating non-rejection as proof."""
    return tuple(
        float(adfuller(x, maxlag=24, autolag=None, regression="c")[1])
        for x in (values, np.diff(values))
    )


def estimate(log_a, log_b):
    """Fit log A = intercept + beta * log B. Inputs must be past closes only."""
    if len(log_a) != len(log_b) or len(log_a) < 100 or not np.isfinite([log_a, log_b]).all():
        raise ValueError("Need aligned finite samples")
    if min(np.std(log_a), np.std(log_b)) < 1e-10:
        raise ValueError("Constant series")
    x = log_b - log_b.mean()
    beta = np.dot(x, log_a - log_a.mean()) / np.dot(x, x)
    model = spread(log_a, log_b, beta)
    p = float(coint(log_a, log_b, trend="c", maxlag=24, autolag=None)[1])
    return model, p
