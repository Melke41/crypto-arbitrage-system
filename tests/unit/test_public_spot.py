import time
from decimal import Decimal

import pytest

from config.settings import SystemSettings
from src.core.models import ExchangeId
from src.main import ArbitrageSystemOrchestrator
from src.market_data.orderbook import ManagedOrderBook
from src.market_data.public_spot import PaperFeed, decode, SYMBOL


def snapshot(exchange, bid, ask):
    if exchange == ExchangeId.BINANCE:
        return decode(
            ManagedOrderBook(exchange, SYMBOL),
            dict(lastUpdateId=1, bids=[[str(bid), "1"]], asks=[[str(ask), "1"]]),
        )
    return snapshot(ExchangeId.BINANCE, bid, ask).model_copy(update={"exchange": exchange})


def test_feed_health_requires_updates():
    engine = ArbitrageSystemOrchestrator()
    feed = engine.public_feed = PaperFeed(engine)
    assert engine.get_health_status()["active_connections"] == 0
    assert engine.get_health_status()["status"] == "DEGRADED"
    for row in feed.stats.values():
        row.update(connected=True, last_ms=int(time.time() * 1000))
    assert engine.get_health_status()["quotes_fresh"]
    feed.stats["KRAKEN"]["last_ms"] -= 1000
    assert not engine.get_health_status()["quotes_fresh"]


def test_no_private_execution_mode():
    with pytest.raises(ValueError):
        PaperFeed(ArbitrageSystemOrchestrator(settings=SystemSettings(execution_mode="TESTNET")))


def test_reject_bad_books():
    with pytest.raises(ValueError, match="invalid book"):
        snapshot(ExchangeId.BINANCE, 51000, 50000)
    state = ManagedOrderBook(ExchangeId.KRAKEN, SYMBOL)
    data = dict(
        symbol=SYMBOL,
        checksum=-1,
        bids=[dict(price=50000, qty=Decimal("1.0"))],
        asks=[dict(price=50001, qty=Decimal("1.0"))],
    )
    with pytest.raises(ValueError, match="checksum"):
        decode(state, dict(channel="book", type="snapshot", data=[data]))


@pytest.mark.asyncio
async def test_stale_counter_book():
    engine = ArbitrageSystemOrchestrator()
    strategy = engine.cross_exchange_strategy
    b = snapshot(ExchangeId.BINANCE, 49990, 50000)
    k = snapshot(ExchangeId.KRAKEN, 50400, 50410)
    strategy.update_book(b.model_copy(update={"local_receipt_timestamp_ms": 1}))
    assert not await strategy.process_orderbook_update(k)
    assert await strategy.process_orderbook_update(b)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bid,reason",
    [
        (49999, "no_positive_quote"),
        (50050, "fees_erased_spread"),
        (50300, "below_threshold"),
        (50400, "qualified"),
    ],
)
async def test_spread_counters(bid, reason):
    engine = ArbitrageSystemOrchestrator(settings=SystemSettings(execution_mode="PAPER"))
    strategy = engine.cross_exchange_strategy
    await strategy.process_orderbook_update(snapshot(ExchangeId.BINANCE, 49990, 50000))
    await strategy.process_orderbook_update(snapshot(ExchangeId.KRAKEN, bid, bid + 10))
    m = engine.get_health_status()["cross_exchange"]
    assert m["updates"] == 2
    assert m["waiting_for_peer"] == m["fresh_pairs"] == 1
    assert m["no_positive_quote"] == (2 if bid < 50000 else 1)
    assert m[reason] == (2 if bid < 50000 else 1)


@pytest.mark.asyncio
async def test_reconnect_discards_cached_quote(monkeypatch):
    import asyncio
    import json
    from unittest.mock import AsyncMock
    from src.market_data import public_spot

    engine = ArbitrageSystemOrchestrator(settings=SystemSettings(execution_mode="PAPER"))
    engine.persistence_writer = AsyncMock()
    feed = PaperFeed(engine)
    ex = ExchangeId.BINANCE
    key = (ex, SYMBOL)
    second = asyncio.Event()
    opens = []

    class Socket:
        async def __aenter__(self):
            opens.append(key in engine.cross_exchange_strategy._books)
            self.sent = False
            return self

        async def __aexit__(self, *args):
            pass

        async def recv(self):
            if self.sent:
                if len(opens) == 1:
                    raise ConnectionError("scripted disconnect")
                second.set()
                await asyncio.Future()
            self.sent = True
            return json.dumps(dict(lastUpdateId=1, bids=[["49990", "1"]], asks=[["50000", "1"]]))

    monkeypatch.setattr(public_spot.websockets, "connect", lambda *a, **kw: Socket())
    feed.tasks.append(asyncio.create_task(feed.listen(ex)))
    try:
        await asyncio.wait_for(second.wait(), timeout=4)
        assert opens == [False, False]
        row = feed.health()[ex.value]
        assert row["connected"] and row["updates"] == 2 and row["errors"] == 1
    finally:
        await feed.stop()
    assert key not in engine.cross_exchange_strategy._books
    assert not feed.health()[ex.value]["connected"]
