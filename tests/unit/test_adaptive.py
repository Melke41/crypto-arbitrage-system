"""No network access needed for these adaptive-pairs checks."""

import numpy as np
import pytest

pytest.importorskip("statsmodels")

from scripts.adaptive_study import execute
from scripts.phase2b import simulate
from src.strategies.adaptive import Forecast, forecasts, ou, stable


def test_no_future_or_current_observation_in_fit():
    rng = np.random.default_rng(42)
    b = rng.normal(0, 0.01, 2200).cumsum()
    a = 0.9 * b + rng.normal(0, 0.02, len(b))
    data = np.column_stack((a, b))
    baseline = forecasts(data)
    data[2180:, 0] += 0.1
    shifted = forecasts(data)
    for method in ("kalman", "ou"):
        for key in ("beta", "scale", "center"):
            np.testing.assert_allclose(
                [getattr(f, key) for f in baseline[method][:21]],
                [getattr(f, key) for f in shifted[method][:21]],
            )
    assert shifted["kalman"][20].z > baseline["kalman"][20].z
    assert shifted["kalman"][21].beta != baseline["kalman"][21].beta


def test_ou_recovers_half_life():
    rng = np.random.default_rng(3)
    x = np.zeros(50000)
    for i, eps in enumerate(rng.normal(size=len(x) - 1)):
        x[i + 1] = 0.9 * x[i] + eps
    mu, scale, k = ou(x)
    assert abs(mu) < 0.2
    assert scale == pytest.approx(1 / np.sqrt(1 - 0.9**2), rel=0.06)
    assert k == pytest.approx(-np.log(0.9), rel=0.08)
    assert ou(np.ones(100)) is None
    assert ou(np.arange(100.0)) is None


def test_regime_checks():
    rng = np.random.default_rng(22)
    b = rng.normal(0, 0.01, 721).cumsum()
    a = b + rng.normal(0, 0.001, 721)
    assert stable(np.column_stack([a, b]), 1)
    assert not stable(np.column_stack([-a, b]), 1)
    a[-1] += 0.08
    assert not stable(np.column_stack([a, b]), 1)


def test_held_signal_cannot_revert_by_model_drift():
    z = np.array([0.0, 2.5, 2.4, 2.3, 0.0, 0.0])
    logs = np.column_stack([z, np.zeros(len(z))])
    signals = [Forecast(1, 0, 1, x) for x in z]
    signals[2] = Forecast(3, 2.4, 1, 0)
    opens = np.array([[1, 1], [20, 10], [100, 100], [101, 99], [120, 98], [90, 100.0]])
    rows, delta, _ = execute(logs, opens, signals, True)
    assert len(rows) == 1
    assert (rows[0]["start"], rows[0]["end"]) == (2, 5)
    assert rows[0]["beta"] == 1 and rows[0]["gross"] == 50
    assert delta.sum() == pytest.approx(48.05)


@pytest.mark.parametrize("reason", ["ou", "regime", "beta"])
def test_rejections(reason):
    z = np.array([0.0, 2.5, 0.0, 0.0])
    logs = np.column_stack([z, np.zeros(len(z))])
    forecasts = [
        Forecast(-1 if reason == "beta" else 1, 0, 1, x, reason != "ou", reason != "regime")
        for x in z
    ]
    rows, delta, counts = execute(logs, np.ones_like(logs), forecasts, True)
    assert counts[reason + "_rejected"] == 1
    assert not rows and np.all(delta == 0)


def test_static_matches_reference():
    rng = np.random.default_rng(4)
    z = rng.normal(size=720) * 1.7
    logs = np.column_stack([z, np.zeros(len(z))])
    prices = np.exp(rng.normal(0, 0.01, logs.shape).cumsum(axis=0))
    stream = [Forecast(1, 0, 1, x) for x in z]
    base, change = simulate(z, prices, 1)
    rows, actual, _ = execute(logs, prices, stream, False)
    assert len(rows) == len(base) > 0
    np.testing.assert_allclose(actual, change)
