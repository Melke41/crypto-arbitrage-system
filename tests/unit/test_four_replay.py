"""Small deterministic checks for the credential-free four-strategy replay."""

import gzip
from decimal import Decimal as D

import pytest

from scripts.four_markets import metadata
from scripts.replay_four import PERP, B, O, Scan, decode_book, fresh, replay
from src.market_data.normalizer import SymbolNormalizer
from src.market_data.timeseries import RollingTimeSeriesBuffer
from src.opportunity.profitability import ProfitabilityCalculator


def row(venue, name):
    return {
        "venue": venue.value,
        "native": name,
        "lot": "0.0001",
        "scale": "0.01" if "SWAP" in name else "1",
        "cost": "0",
        "tick": "0.1",
        "minimum": "0.0001",
    }


def payload(bid="99", ask="100", seq=1):
    return {"bids": [[bid, "100"]], "asks": [[ask, "100"]], "seqId": seq}


def okx(name, data, channel="books5"):
    return {"arg": {"instId": name, "channel": channel}, "data": [data]}


def test_contracts_and_symbols():
    meta = metadata(row(O, "BTC-USDT-SWAP"))
    assert meta.symbol == PERP
    assert SymbolNormalizer.to_native(O, meta.symbol) == "BTC-USDT-SWAP"
    b = decode_book(1000, meta, D(".01"), payload())
    assert b.best_bid.quantity == 1
    assert fresh(1250, b) and not fresh(1251, b) and not fresh(999, b)
    with pytest.raises(ValueError):
        decode_book(1000, meta, D(".01"), payload("100", "100"))


@pytest.mark.asyncio
async def test_replay_clock_peer_and_disconnect():
    s = Scan([row(B, "BTCUSDT"), row(O, "BTC-USDT")])
    msg = {"stream": "btcusdt@depth10@100ms", "data": payload()}
    await s.ingest(1000, "binance", msg)
    await s.ingest(1100, "okx", okx("BTC-USDT", payload("101", "102")))
    assert s.cross.metrics["qualified"] == 1
    msg["data"]["seqId"] = 2
    await s.ingest(1200, "binance", msg)
    assert s.cross.metrics["qualified"] == 2
    await s.ingest(1250, "okx", None)
    msg["data"]["seqId"] = 3
    await s.ingest(1251, "binance", msg)
    assert s.cross.metrics["fresh_pairs"] == 2
    await s.ingest(1600, "okx", okx("BTC-USDT", payload("101", "102")))
    assert s.cross.metrics["fresh_pairs"] == 2


def test_triangle_budget():
    meta = metadata(row(B, "BTCUSDT"))
    p = payload()
    p["asks"] = [["100", "1"], ["110", "2"]]
    book = decode_book(1000, meta, D(1), p)
    ok, output, vwap, qty, *_ = ProfitabilityCalculator.execute_triangular_hop(
        D(210), "USDT", "BTC", book, meta
    )
    assert ok and qty == 2 and output == D("1.998")
    assert vwap * qty == 210


@pytest.mark.asyncio
async def test_funding_needs_all_feeds_and_charges_both_sides():
    s = Scan([row(O, "BTC-USDT"), row(O, "BTC-USDT-SWAP")])
    await s.ingest(1000, "okx", okx("BTC-USDT", payload("49999", "50000")))
    await s.ingest(1001, "okx", okx("BTC-USDT-SWAP", payload("50001", "50002")))
    assert s.stats["funding OKX"]["fresh"] == 0
    await s.ingest(1002, "okx", okx("BTC-USDT-SWAP", {"markPx": "50001"}, "mark-price"))
    await s.ingest(
        1003,
        "okx",
        okx(
            "BTC-USDT-SWAP",
            {"fundingTime": "28800000", "nextFundingTime": "57600000", "fundingRate": "0.0005"},
            "funding-rate",
        ),
    )
    await s.ingest(1004, "okx", okx("BTC-USDT-SWAP", payload("50001", "50002", 2)))
    stats = s.stats["funding OKX"]
    assert stats["rate_and_depth_pass"] == 1
    assert stats["one_payment_convergence_bp"] < 0


def test_elapsed_seconds():
    fast, slow = RollingTimeSeriesBuffer(), RollingTimeSeriesBuffer()
    for i in range(50):
        for delta, buf in ((1000, fast), (2000, slow)):
            buf.append(i * delta, D(101 if i % 2 else 100), D(100))
    assert abs(slow.estimate_half_life(D(1)) - 2 * fast.estimate_half_life(D(1))) <= D(".02")


@pytest.mark.asyncio
async def test_short_recording_is_not_reported_as_full(tmp_path):
    path = tmp_path / "short.gz"
    with gzip.open(path, "wt") as stream:
        stream.write("1000 okx null\n")
    with pytest.raises(ValueError, match="Incomplete recording"):
        await replay(path, [])


@pytest.mark.parametrize("direction", [-1, 1])
def test_stat_round_trip_costs_and_signed_target(direction):
    from src.core.models import StatArbAction, StatArbSignal

    a, b = metadata(row(B, "ETHUSDT")), metadata(row(B, "BTCUSDT"))
    ba, bb = (decode_book(1000, meta, D(1), payload("99.99", "100")) for meta in (a, b))
    signal = StatArbSignal(
        pair_id="ETH_BTC_SPREAD",
        symbol_a=a.symbol,
        symbol_b=b.symbol,
        hedge_ratio_beta=1,
        spread_value=D("0.0025") * direction,
        spread_mean=0,
        spread_std="0.001",
        z_score=D("2.5") * direction,
        action=StatArbAction.ENTER_LONG_SPREAD
        if direction < 0
        else StatArbAction.ENTER_SHORT_SPREAD,
    )
    opp = ProfitabilityCalculator.evaluate_stat_arb(signal, ba, bb, a, b)
    assert opp is not None
    assert abs(opp.gross_edge_bps - D("10.5")) < D(".01")
    assert abs(opp.net_edge_bps - D("-10.5")) < D(".01")
    assert opp.expected_net_profit < 0
