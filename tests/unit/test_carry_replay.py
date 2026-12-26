import numpy as np
import pandas as pd
import pytest

from src.strategies.carry_replay import forecasts, margin_distance, replay


def book(n=360):
    index = pd.date_range("2025-01-01", periods=n, freq="h", tz="UTC")
    m = pd.DataFrame(100.0, index=index, columns=["spot", "perp", "mark", "high"])
    m["rate"] = np.where(np.arange(n) % 8 == 0, 0.0001, np.nan)
    m["payment"] = m.rate.fillna(0) * m.mark
    return m


def test_decisions_lag_settlements():
    m = book()
    m.iloc[168, m.columns.get_loc("rate")] = 0.0009
    f = forecasts(m)
    assert f.week.iloc[168] == pytest.approx(21)
    assert f.week.iloc[169] == pytest.approx(29)
    assert f.bps8.iloc[169] == pytest.approx(9)
    assert np.isnan(f.rate.iloc[168])
    assert not replay(m, f, "persistence", 5)[0]


def test_four_fills_and_negative_settlement():
    m = book(193)
    m.loc[m.index[8], "rate"] = -0.0004
    m["payment"] = m.rate.fillna(0) * m.mark
    rows, marks = replay(m, forecasts(m), "passive", 5)
    (row,) = rows
    assert row["settlements"] == 23
    assert row["funding"] == pytest.approx(1.8)
    assert row["cost"] == pytest.approx(3.4)
    assert marks.sum() == pytest.approx(-1.6)
    assert row["stress_net"] == pytest.approx(-2.4)
    assert row["maker_net"] == pytest.approx(1.0)


def test_offsetting_price_moves_and_basis_sign():
    m = book()
    m.iloc[-1, :2] = [110, 111]
    row = replay(m, forecasts(m), "passive", 5.5)[0][0]
    assert row["spot_gain"] == 100
    assert row["short_gain"] == -110
    assert row["basis_gain"] == -10
    assert row["cost"] == pytest.approx((210 * 11 + 211 * 6.5) / 1000)


def test_margin_guard_uses_next_open():
    m = book()
    m.loc[m.index[16], "high"] = 140
    row = replay(m, forecasts(m), "passive", 5)[0][0]
    assert row["exit"] == m.index[17] and row["reason"] == "margin"
    assert row["settlements"] == 2
    assert row["min_distance_2x"] < row["min_distance"] < 0.35
    assert margin_distance(100, 160, 0, 2) < 0


def test_persistence_and_timeout():
    m = book()
    m["rate"] = m.rate * 3
    m["payment"] = m.rate.fillna(0) * m.mark
    (row,) = replay(m, forecasts(m), "persistence", 5)[0]
    assert row["entry"] == m.index[169]
    assert row["settlements"] == 21 and row["hours"] == 168
    assert row["net"] == pytest.approx(2.9)


def test_reversal_includes_last_payment():
    m = book()
    m.loc[m.index[8], "rate"] = 0.0004
    m.loc[m.index[16], "rate"] = -0.0001
    m["payment"] = m.rate.fillna(0) * m.mark
    (row,) = replay(m, forecasts(m), "threshold", 5)[0]
    assert row["entry"] == m.index[9]
    assert row["exit"] == m.index[17]
    assert row["reason"] == "reversal" and row["funding"] == pytest.approx(-0.1)
