from collections import defaultdict

import numpy as np
import pytest

from scripts.cross_funding_pilot import attempt, recent
from scripts.cross_funding_study import rank
from src.strategies.cross_funding import position, select


def sample():
    return {
        "price": np.full((10, 2), 100.0),
        "adverse": np.full((10, 2, 2), 100.0),
        "funding": np.zeros((10, 2)),
    }


def test_inclusive_hurdle_and_cap():
    assert select({"A": -40, "B": 39}, "strict") == [("A", -40, 1.0)]
    assert select({"A": 10}, "scaled") == [("A", 10, 0.25)]
    assert len(select({str(i): i for i in range(20)}, "top6")) == 6


def test_forecast_uses_only_completed_hours():
    rates = np.zeros((200, 2))
    rates[1] = [0.001, 0.0001]
    rates[169] = [0.01, 0]
    data = {"X": {"rate": rates, "price": np.ones_like(rates)}}
    assert rank(data, 169)["X"] == pytest.approx(9)
    rates[1, 0] = np.nan
    assert rank(data, 169) == {}


@pytest.mark.parametrize("direction", [1, -1])
def test_payment_signs_cash_and_boundaries(direction):
    bars = sample()
    bars["funding"][[0, -1]] = 10
    bars["funding"][1] = [0.04, -0.02]
    bars["price"][-1] = [101.0, 102.0]
    trade, marks = position(bars, 50 * direction, 900)
    assert trade["funding"] == pytest.approx(0.54 * direction)
    assert trade["basis"] == pytest.approx(9 * direction)
    assert trade["cost"] == pytest.approx(9 * (201 * 6 + 202 * 6.5) / 10000)
    assert marks.sum() == pytest.approx(trade["net"])


def test_guard_uses_next_open_and_excludes_exit_payment():
    bars = sample()
    bars["adverse"][4, 0, 1] = 140
    bars["funding"][5, 0] = 10
    trade, _ = position(bars, 50, 900)
    assert trade["hours"] == 5 and trade["reason"] == "guard"
    assert trade["funding"] == 0
    assert trade["distance_2x"] < trade["distance_1x"] < 0.35


def test_venue_data_gap_halts():
    bars = sample()
    bars["price"][4, 1] = np.nan
    with pytest.raises(ValueError):
        position(bars, 50, 900)


def test_maker_queue_and_hedge_wait():
    quote = {"a": [["101", "10"]], "b": [["100", "5"]]}
    streams = defaultdict(lambda: ([], []))
    streams["depth"] = ([0], [quote])
    streams["trades"] = ([300], [{"m": True, "p": "100", "q": "13", "T": 200}])
    assert attempt(streams, 0, True)["outcome"] == "partial"
    streams["trades"][1][0]["q"] = "14"
    assert attempt(streams, 0, True)["outcome"] == "hedge_stale"
    streams["hedge"] = ([299, 550, 551], [quote, {"b": [["99", "8"]]}, quote])
    assert attempt(streams, 0, True)["outcome"] == "hedge_thin"
    streams["hedge"][1][1]["b"][0][1] = "9"
    assert attempt(streams, 0, True)["adverse_bp"] == pytest.approx(100)


def test_receipt_cutoffs():
    assert recent(([10], [1]), 510) == 1
    assert recent(([10], [1]), 511) is None
    assert recent(([10], [1]), 9) is None
