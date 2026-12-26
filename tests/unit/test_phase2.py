"""Causality, execution and estimator checks for the research extra."""

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("statsmodels")

from scripts.phase2 import TRAIN, WEEK, simulate, study
from src.strategies.pair_model import Spread, estimate


def test_cointegrated():
    rng = np.random.default_rng(10)
    x = rng.normal(size=2000).cumsum()
    y = 1.4 * x + 3 + rng.normal(size=len(x))
    fit, p = estimate(y, x)
    assert fit.beta == pytest.approx(1.4, abs=0.01)
    assert p < 0.025


def test_flat():
    with pytest.raises(ValueError):
        estimate(np.arange(120), np.ones(120))


def test_next_open_and_both_fees():
    logs = np.array([[2.3, 0], [0, 0], [0, 0]])
    opens = np.array([[99, 99], [100, 100], [98, 100]])
    (row,) = simulate(Spread(1, 0, 1), logs, opens, range(3))
    assert (row["entry"], row["exit"]) == (1, 2)
    assert row["gross"] == 10
    assert row["net_10bp"] == pytest.approx(10 - 1.99)


def test_reset_after_stop():
    logs = np.column_stack(([2.3, 4.2, 3.0, 2.4, 0, 0], np.zeros(6)))
    args = Spread(1, 0, 1), logs, np.ones_like(logs), range(6)
    assert len(simulate(*args)) == 2
    assert [r["reason"] for r in simulate(*args, require_reset=True)] == ["stop"]


def test_future_prices_do_not_change_fit():
    n = TRAIN + WEEK
    rng = np.random.default_rng(1)
    data = pd.DataFrame(index=pd.date_range("2024-01-01", periods=n, freq="h", tz="UTC"))
    for sym in ("ETH", "BTC", "SOL"):
        series = np.exp(rng.normal(0, 0.01, n).cumsum())
        data[sym + "USDT_open"] = series
        data[sym + "USDT_close"] = series
    baseline, _ = study(data)
    data.iloc[TRAIN:] *= 10
    changed, _ = study(data)
    pd.testing.assert_frame_equal(baseline, changed)
    assert (baseline.train_last < baseline.week).all()
