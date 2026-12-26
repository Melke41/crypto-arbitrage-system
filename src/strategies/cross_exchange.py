"""Strategy 1: Cross-Exchange Spot Arbitrage Engine.

Detects and evaluates simultaneous buy-low / sell-high opportunities across
Binance Spot and Kraken Spot using pre-funded inventory and depth-walked VWAP.
"""

from __future__ import annotations

from collections import Counter
import logging
import time
from decimal import Decimal
from typing import Optional

from src.core.models import (
    ArbitrageOpportunity,
    ExchangeId,
    NormalizedOrderBook,
    StrategyType,
)
from src.market_data.market_registry import MarketRegistry
from src.opportunity.evaluator import OpportunityEvaluator
from src.opportunity.profitability import ProfitabilityCalculator
from src.strategies.base_strategy import BaseStrategy

logger = logging.getLogger(__name__)


class CrossExchangeStrategy(BaseStrategy):
    """Strategy 1: Binance Spot vs. Kraken Spot Pre-Funded Arbitrage."""

    def __init__(
        self,
        market_registry: MarketRegistry,
        evaluator: Optional[OpportunityEvaluator] = None,
        max_notional_per_trade: Decimal = Decimal("1000.0"),
        min_net_edge_bps: Decimal = Decimal("15.0"),
        peer: ExchangeId = ExchangeId.KRAKEN,
    ) -> None:
        super().__init__(
            strategy_type=StrategyType.CROSS_EXCHANGE,
            name="CROSS_EXCHANGE_SPOT",
            market_registry=market_registry,
            evaluator=evaluator,
        )
        if peer == ExchangeId.BINANCE:
            raise ValueError("Peer must differ from Binance")
        self.peer = peer
        self.metrics: Counter[str] = Counter()
        self.max_notional = max_notional_per_trade
        self.min_net_edge_bps = min_net_edge_bps
        self.freshness = evaluator or OpportunityEvaluator()

        # Cache of latest NormalizedOrderBook: (exchange, canonical_symbol)
        self._books: dict[tuple[ExchangeId, str], NormalizedOrderBook] = {}

    def update_book(self, book: NormalizedOrderBook) -> None:
        """Store latest normalized order book in memory cache."""
        self._books[(book.exchange, book.symbol)] = book

    async def process_orderbook_update(
        self, book: NormalizedOrderBook, *, now_ms: Optional[int] = None
    ) -> list[ArbitrageOpportunity]:
        """Evaluate cross-exchange arbitrage upon order book update."""
        if book.exchange not in (ExchangeId.BINANCE, self.peer):
            return []
        self.metrics["updates"] += 1
        self.update_book(book)
        detected: list[ArbitrageOpportunity] = []

        symbol = book.symbol
        current_exchange = book.exchange
        counter_exchange = (
            self.peer if current_exchange == ExchangeId.BINANCE else ExchangeId.BINANCE
        )

        counter_book = self._books.get((counter_exchange, symbol))
        if not counter_book:
            self.metrics["waiting_for_peer"] += 1
            return detected

        if self.freshness:
            now = int(time.time() * 1000) if now_ms is None else now_ms
            if any(
                not self.freshness.validate_book_freshness(b, now)[0] for b in (book, counter_book)
            ):
                self.metrics["stale_or_invalid"] += 1
                return detected

        meta_curr = self.registry.get(current_exchange, symbol)
        meta_count = self.registry.get(counter_exchange, symbol)

        if not meta_curr or not meta_count:
            self.metrics["missing_metadata"] += 1
            return detected

        self.metrics["fresh_pairs"] += 1
        for buy, sell, buy_meta, sell_meta in (
            (book, counter_book, meta_curr, meta_count),
            (counter_book, book, meta_count, meta_curr),
        ):
            if not buy.best_ask or not sell.best_bid or sell.best_bid.price <= buy.best_ask.price:
                self.metrics["no_positive_quote"] += 1
                continue
            opp = ProfitabilityCalculator.evaluate_cross_exchange(
                book_buy=buy,
                book_sell=sell,
                meta_buy=buy_meta,
                meta_sell=sell_meta,
                target_notional=self.max_notional,
                min_net_edge_bps=self.min_net_edge_bps,
            )
            if opp is None:
                self.metrics["size_or_depth"] += 1
                continue
            if opp.legs[1].expected_price <= opp.legs[0].expected_price:
                self.metrics["depth_erased_spread"] += 1
            elif opp.expected_net_profit <= 0:
                self.metrics["fees_erased_spread"] += 1
            elif opp.net_edge_bps < self.min_net_edge_bps:
                self.metrics["below_threshold"] += 1
            else:
                self.metrics["qualified"] += 1
            if self.evaluator:
                opp = await self.evaluator.evaluate_and_emit(opp, [book, counter_book])
            if opp:
                detected.append(opp)

        return detected
