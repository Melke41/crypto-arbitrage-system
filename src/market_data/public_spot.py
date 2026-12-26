"""Public BTC/USDT top-ten books for the paper CLI only."""

import asyncio
import json
import logging
import time
from decimal import Decimal

import websockets

from src.core.models import ExchangeId
from src.market_data.normalizer import normalize_binance_snapshot, normalize_kraken_snapshot
from src.market_data.orderbook import ManagedOrderBook

URLS = {
    ExchangeId.BINANCE: "wss://stream.binance.com:443/ws/btcusdt@depth10@100ms",
    ExchangeId.KRAKEN: "wss://ws.kraken.com/v2",
}
SYMBOL = "BTC/USDT"


def decode(state, msg):
    if state.exchange == ExchangeId.BINANCE:
        if msg["lastUpdateId"] <= state.sequence_id:
            return None
        state.sequence_id = msg["lastUpdateId"]
        book = normalize_binance_snapshot("BTCUSDT", msg)
    else:
        if msg.get("success") is False:
            raise ValueError("Kraken subscription failed")
        if msg.get("channel") != "book":
            return None
        data = msg["data"][0]
        if data["symbol"] != SYMBOL:
            raise ValueError("unexpected Kraken pair")
        if msg["type"] == "snapshot":
            state.set_snapshot(normalize_kraken_snapshot(msg))
        elif state.is_hydrated and msg["type"] == "update":
            state.apply_level_updates(data.get("bids", []), data.get("asks", []))
            for side, reverse in [(state.bids, True), (state.asks, False)]:
                for price in sorted(side, reverse=reverse)[10:]:
                    del side[price]
        else:
            raise ValueError("missing Kraken snapshot")
        if state.calculate_kraken_checksum() != data["checksum"]:
            raise ValueError("Kraken checksum mismatch")
        state.checksum = data["checksum"]
        state.local_receipt_timestamp_ms = int(time.time() * 1000)
        book = state.to_normalized()
    if (
        not book.bids
        or not book.asks
        or book.bids[0].price >= book.asks[0].price
        or any(x.quantity <= 0 or x.price <= 0 for x in book.asks + book.bids)
    ):
        raise ValueError("invalid book")
    return book


class PaperFeed:
    def __init__(self, engine):
        if engine.settings.execution_mode != "PAPER":
            raise ValueError("Public feed requires PAPER mode")
        self.engine = engine
        self.lock = asyncio.Lock()
        self.tasks = []
        self.stats = {ex.value: dict(connected=False, updates=0, errors=0) for ex in URLS}

    def health(self):
        now = int(time.time() * 1000)
        result = {}
        for ex, stats in self.stats.items():
            age = now - stats["last_ms"] if "last_ms" in stats else None
            fresh = (
                stats["connected"]
                and age is not None
                and 0 <= age <= self.engine.settings.max_data_age_ms
            )
            result[ex] = dict(stats, age_ms=age, fresh=fresh)
        return result

    def start(self):
        if not self.tasks:
            self.tasks = [asyncio.create_task(self.listen(ex)) for ex in URLS]

    async def stop(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()

    async def listen(self, ex):
        stats = self.stats[ex.value]
        delay = 1
        while True:
            state = ManagedOrderBook(ex, SYMBOL)
            try:
                async with websockets.connect(URLS[ex], open_timeout=10, close_timeout=2) as ws:
                    if ex == ExchangeId.KRAKEN:
                        await ws.send(
                            json.dumps(
                                dict(
                                    method="subscribe",
                                    params=dict(channel="book", symbol=[SYMBOL], depth=10),
                                )
                            )
                        )
                    while True:
                        msg = json.loads(await asyncio.wait_for(ws.recv(), 15), parse_float=Decimal)
                        book = decode(state, msg)
                        if book is None:
                            continue
                        async with self.lock:
                            await self.engine.handle_orderbook_update(book)
                            stats.update(
                                connected=True,
                                updates=stats["updates"] + 1,
                                last_ms=book.local_receipt_timestamp_ms,
                                bid=str(book.bids[0].price),
                                ask=str(book.asks[0].price),
                            )
                            delay = 1
            except Exception as exc:
                stats["errors"] += 1
                logging.warning("%s public feed restarting: %s", ex.value, exc)
            finally:
                stats["connected"] = False
                self.engine.cross_exchange_strategy._books.pop((ex, SYMBOL), None)
            await asyncio.sleep(delay)
            delay = min(30, delay * 2)
