"""Offline opportunity screening on recorded public quotes. No order or account APIs."""

import argparse
import asyncio
import gzip
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path

from scripts.four_markets import metadata
from src.core.models import (
    ExchangeId,
    FundingRateSnapshot,
    NormalizedOrderBook,
    OrderBookLevel,
    OrderSide,
)
from src.market_data.market_registry import MarketRegistry
from src.strategies.cross_exchange import CrossExchangeStrategy
from src.strategies.funding_basis import FundingBasisStrategy
from src.strategies.stat_arb import StatArbStrategy
from src.strategies.triangular import TriangularStrategy

B, O = ExchangeId.BINANCE, ExchangeId.OKX
BTC, ETH, SOL, ETH_BTC, PERP = "BTC/USDT", "ETH/USDT", "SOL/USDT", "ETH/BTC", "BTC/USDT:USDT"
BP = D(10000)


def utc(ms):
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat()


def decode_book(t, meta, scale, data):
    def levels(side):
        return [OrderBookLevel(price=row[0], quantity=D(row[1]) * scale) for row in data[side]]

    book = NormalizedOrderBook(
        exchange=meta.exchange,
        symbol=meta.symbol,
        asks=levels("asks"),
        bids=levels("bids"),
        local_receipt_timestamp_ms=t,
        exchange_timestamp_ms=int(data.get("ts", 0)),
        sequence_id=int(data.get("lastUpdateId", data.get("seqId", 0))),
    )
    if not book.bids or not book.asks or book.best_bid.price >= book.best_ask.price:
        raise ValueError("Empty or crossed book")
    for side in (book.bids, book.asks):
        if any(x.quantity <= 0 or x.price <= 0 for x in side):
            raise ValueError("Invalid level")
    if any(a.price <= b.price for a, b in zip(book.bids, book.bids[1:])) or any(
        a.price >= b.price for a, b in zip(book.asks, book.asks[1:])
    ):
        raise ValueError("Unsorted book")
    return book


def fresh(t, *books):
    return all(
        book is not None and 0 <= t - book.local_receipt_timestamp_ms <= 250 for book in books
    )


def peak(stats, name, value, t):
    if name not in stats or value > stats[name]:
        stats[name] = value
        stats[name + "_utc"] = utc(t)


def record(stats, opp, t, threshold):
    stats["priced"] += 1
    peak(stats, "best_net_bp", opp.net_edge_bps, t)
    if opp.net_edge_bps > 0:
        stats["positive_net"] += 1
        if opp.net_edge_bps >= threshold:
            stats["qualified"] += 1


class Scan:
    def __init__(self, filters, spot=10, swap=5):
        if not all(D(str(x)).is_finite() and 0 <= x < 10000 for x in (spot, swap)):
            raise ValueError("Invalid taker fee")
        self.registry = MarketRegistry()
        self.instruments = {}
        for row in filters:
            meta = metadata(row, spot, swap)
            self.registry.register(meta)
            self.instruments[meta.exchange, meta.native_symbol] = meta, D(row["scale"])
        self.books = {}
        self.aux = {}
        self.events = Counter()
        self.cross = CrossExchangeStrategy(self.registry, peer=O)
        self.tri = {
            ex: TriangularStrategy(
                exchange=ex,
                market_registry=self.registry,
                custom_cycles=[["USDT", "BTC", "ETH", "USDT"], ["USDT", "ETH", "BTC", "USDT"]],
            )
            for ex in (B, O)
        }
        self.carry = FundingBasisStrategy(self.registry)
        # Independent caches prevent combining a Binance price with an OKX hedge.
        self.pairs = {}
        for ex in (B, O):
            for cfg in StatArbStrategy(self.registry)._pairs.values():
                self.pairs[ex, cfg.pair_id] = (
                    cfg,
                    StatArbStrategy(self.registry, pair_configs=[cfg]),
                )
        self.open_signals = {}
        self.closed = []
        self.stats = defaultdict(Counter)
        for key in ["cross " + s for s in (BTC, ETH, SOL)] + [
            "triangle " + e.value for e in (B, O)
        ]:
            self.stats[key].update(
                {
                    "directions": 0,
                    "positive_quote": 0,
                    "priced": 0,
                    "positive_net": 0,
                    "qualified": 0,
                }
            )
        self.stats["funding OKX"].update(
            {"fresh": 0, "rate_and_depth_pass": 0, "positive_projection": 0}
        )
        for ex, name in self.pairs:
            self.stats["stat " + ex.value + " " + name].update(
                {
                    "checks": 0,
                    "fresh": 0,
                    "ready": 0,
                    "entry_band": 0,
                    "half_life_pass": 0,
                    "priced": 0,
                    "positive_net": 0,
                    "qualified": 0,
                }
            )
        self.fees = {"spot_bp": spot, "perp_bp": swap}

    async def ingest(self, t, venue, msg):
        ex = ExchangeId(venue.upper())
        if msg is None:
            self.events[venue + " disconnects"] += 1
            self.books = {k: v for k, v in self.books.items() if k[0] != ex}
            if ex == O:
                self.aux.clear()
            return
        if ex == B:
            name = msg["stream"].split("@")[0].upper()
            data = msg["data"]
        else:
            name = msg["arg"]["instId"]
            channel = msg["arg"]["channel"]
            data = msg["data"][0]
            if channel != "books5":
                self.events[channel] += 1
                self.aux[channel] = (t, data)
                return
        self.events[venue + " " + name] += 1
        meta, scale = self.instruments[ex, name]
        sym = meta.symbol
        key = ex, sym
        try:
            book = decode_book(t, meta, scale, data)
        except ValueError:
            self.books.pop(key, None)
            self.events["invalid"] += 1
            return
        prev = self.books.get(key)
        if prev is not None and book.sequence_id <= prev.sequence_id:
            self.events["nonadvancing"] += 1
            return
        self.books[key] = book
        if sym in (BTC, ETH, SOL):
            self.stats["cross " + sym]["updates"] += 1
            other = self.books.get((B if ex == O else O, sym))
            if fresh(t, book, other):
                await self.compare(t, book, other)
        if sym in (BTC, ETH, ETH_BTC):
            self.stats["triangle " + ex.value]["updates"] += 1
            legs = [self.books.get((ex, s)) for s in (BTC, ETH, ETH_BTC)]
            if fresh(t, *legs):
                await self.triangle(t, book, legs)
        if ex == O and sym in (BTC, PERP):
            self.stats["funding OKX"]["updates"] += 1
            await self.funding(t)

    async def compare(self, t, book, other):
        self.cross.update_book(other)
        stats = self.stats["cross " + book.symbol]
        stats["directions"] += 2
        for buy, sell in [(book, other), (other, book)]:
            gap = (sell.best_bid.price / buy.best_ask.price - 1) * BP
            if gap > 0:
                stats["positive_quote"] += 1
            if "best_quote_bp" not in stats or gap > stats["best_quote_bp"]:
                stats["best_buy"] = buy.exchange.value
                peak(stats, "best_quote_bp", gap, t)
        for opp in await self.cross.process_orderbook_update(book, now_ms=t):
            record(stats, opp, t, self.cross.min_net_edge_bps)
            gross = (opp.legs[1].expected_price / opp.legs[0].expected_price - 1) * BP
            peak(stats, "best_depth_bp", gross, t)

    async def triangle(self, t, book, legs):
        engine = self.tri[book.exchange]
        for leg in legs:
            engine.update_book(leg)
        stats = self.stats["triangle " + book.exchange.value]
        stats["directions"] += 2
        btc, eth, link = legs
        for ratio in (
            eth.best_bid.price / btc.best_ask.price / link.best_ask.price,
            link.best_bid.price * btc.best_bid.price / eth.best_ask.price,
        ):
            peak(stats, "best_quote_bp", (ratio - 1) * BP, t)
            if ratio > 1:
                stats["positive_quote"] += 1
        for opp in await engine.process_orderbook_update(book):
            record(stats, opp, t, engine.min_net_edge_bps)

    async def funding(self, t):
        spot, perp = [self.books.get((O, s)) for s in (BTC, PERP)]
        if not fresh(t, spot, perp) or not {"mark-price", "funding-rate"} <= self.aux.keys():
            return
        mt, mark = self.aux["mark-price"]
        rt, rate = self.aux["funding-rate"]
        due = int(rate["fundingTime"])
        if t - mt > 1000 or t - rt > 120000 or due <= t:
            return
        if int(rate["nextFundingTime"]) - due != 28800000:
            raise ValueError("Only eight-hour funding is supported in this experiment")
        snap = FundingRateSnapshot(
            exchange=O,
            symbol=PERP,
            spot_mid_price=spot.mid_price,
            mark_price=mark["markPx"],
            current_funding_rate=rate["fundingRate"],
            next_funding_timestamp_ms=due,
            local_receipt_timestamp_ms=rt,
        )
        self.carry.update_spot_book(spot)
        self.carry.update_funding_snapshot(snap)
        stats = self.stats["funding OKX"]
        stats["fresh"] += 1
        stats["next_settlement"] = utc(due)
        bp = snap.current_funding_rate * BP
        peak(stats, "best_rate_bp", bp, t)
        stats["min_rate_bp"] = min(bp, stats.get("min_rate_bp", bp))
        peak(stats, "best_entry_basis_bp", (perp.best_bid.price / spot.best_ask.price - 1) * BP, t)
        # Do not count the engine's annualized yield proxy as trade P&L.
        for opp in await self.carry.process_orderbook_update(perp):
            stats["rate_and_depth_pass"] += 1
            spot_leg, swap_leg = opp.legs
            fees = 2 * (spot_leg.expected_fee + swap_leg.expected_fee)
            projected = (
                swap_leg.expected_price * (1 + snap.current_funding_rate) - spot_leg.expected_price
            ) * spot_leg.expected_qty - fees
            peak(stats, "one_payment_convergence_bp", projected / opp.target_notional * BP, t)
            if projected > 0:
                stats["positive_projection"] += 1

    def shadow_exit(self, t, cfg, a, b):
        """Follow one signal per pair even when the economic filter rejects it."""
        key = a.exchange.value + " " + cfg.pair_id
        if key not in self.open_signals:
            return
        entry, opp, entry_z = self.open_signals[key]
        signed_z = cfg.last_z if entry_z > 0 else -cfg.last_z
        if signed_z > cfg.z_exit and signed_z < cfg.z_stop:
            return
        gross = fees = D(0)
        for book, leg in zip((a, b), opp.legs, strict=True):
            qty = leg.expected_qty
            long = leg.side == OrderSide.BUY
            px, filled = (book.vwap_bid if long else book.vwap_ask)(qty)
            if filled < qty:
                return
            meta = self.registry.get(book.exchange, book.symbol)
            if not meta.validate_order(px, qty)[0]:
                return
            gross += (px - leg.expected_price) * qty * (1 if long else -1)
            fees += leg.expected_fee + px * qty * meta.taker_fee_rate
        self.closed.append(
            {
                "pair": key,
                "entry": utc(entry),
                "exit": utc(t),
                "reason": "stop" if signed_z >= cfg.z_stop else "reversion",
                "entry_z": entry_z,
                "exit_z": cfg.last_z,
                "gross_usdt": gross,
                "fees_usdt": fees,
                "net_usdt": gross - fees,
                "net_bp": (gross - fees) / opp.target_notional * BP,
            }
        )
        del self.open_signals[key]

    async def sample(self, t):
        for (ex, name), (cfg, engine) in self.pairs.items():
            a, b = [self.books.get((ex, s)) for s in (cfg.symbol_a, cfg.symbol_b)]
            stats = self.stats["stat " + ex.value + " " + name]
            stats["checks"] += 1
            if not fresh(t, a, b):
                continue
            stats["fresh"] += 1
            engine.update_book(b)
            opps = await engine.process_orderbook_update(a, now_ms=t)
            if cfg.last_z is None:
                continue
            stats["ready"] += 1
            self.shadow_exit(t, cfg, a, b)
            z = abs(cfg.last_z)
            peak(stats, "max_abs_z", z, t)
            if cfg.z_entry <= z < cfg.z_stop:
                stats["entry_band"] += 1
                if cfg.last_half_life is None:
                    stats["unknown_half_life"] += 1
                    continue
                if cfg.min_half_life <= cfg.last_half_life <= cfg.max_half_life:
                    stats["half_life_pass"] += 1
            for opp in opps:
                peak(stats, "best_model_gross_bp", opp.gross_edge_bps, t)
                record(stats, opp, t, D(15))
                self.open_signals.setdefault(ex.value + " " + name, (t, opp, cfg.last_z))


async def replay(path, filters, seconds=900, spot=10, swap=5):
    scan = Scan(filters, spot, swap)
    start = None
    previous = 0
    with gzip.open(path, "rt") as f:
        for line in f:
            raw, venue, body = line.split(" ", 2)
            t = int(raw)
            if t < previous:
                raise ValueError("Non-monotone receipt clock")
            previous = t
            if start is None:
                start = t
                end = start + seconds * 1000
                tick = start + 1000
            while tick <= min(t, end):
                await scan.sample(tick)
                tick += 1000
            if t >= end:
                break
            await scan.ingest(t, venue, json.loads(body))
        else:
            raise ValueError("Incomplete recording")
    return {
        "start": utc(start),
        "end": utc(end),
        "seconds": seconds,
        "fees": scan.fees,
        "thresholds": {
            "cross_net_bp": scan.cross.min_net_edge_bps,
            "triangle_net_bp": scan.tri[B].min_net_edge_bps,
            "funding_bp_8h": scan.carry.min_funding_bps,
            "funding_annual_pct": scan.carry.min_ann_yield,
            "stat_net_bp": 15,
        },
        "coverage": {
            name: bool(
                s.get("directions") or s.get("ready") or (name == "funding OKX" and s["fresh"])
            )
            for name, s in scan.stats.items()
        },
        "events": scan.events,
        "cross": scan.cross.metrics,
        "strategies": scan.stats,
        "shadow_closed": scan.closed,
        "shadow_open": {key: utc(x[0]) for key, x in scan.open_signals.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("recording", type=Path)
    parser.add_argument("filters", type=Path)
    parser.add_argument("--seconds", type=int, default=900)
    parser.add_argument("--spot-bp", type=float, default=10)
    parser.add_argument("--swap-bp", type=float, default=5)
    args = parser.parse_args()
    result = asyncio.run(
        replay(
            args.recording,
            json.loads(args.filters.read_text()),
            args.seconds,
            args.spot_bp,
            args.swap_bp,
        )
    )
    print(json.dumps(result, default=float, indent=2))
