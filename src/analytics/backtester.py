"""Deterministic historical event-replay backtester for all 4 strategies."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, Union

from config.settings import SystemSettings
from src.analytics.performance import PerformanceAnalyzer, PerformanceReport
from src.core.models import (
    FundingRateSnapshot,
    NormalizedOrderBook,
)
from src.main import ArbitrageSystemOrchestrator

MarketEvent = Union[NormalizedOrderBook, FundingRateSnapshot]


class HistoricalReplayBacktester:
    """Historical event-replay simulation engine testing the full production trading pipeline."""

    def __init__(
        self,
        orchestrator: Optional[ArbitrageSystemOrchestrator] = None,
        initial_capital_usdt: Decimal = Decimal("20000.0"),
    ) -> None:
        self.orchestrator = orchestrator or ArbitrageSystemOrchestrator(
            settings=SystemSettings(execution_mode="PAPER")
        )
        self.initial_capital_usdt = initial_capital_usdt

    async def run(self, events: list[MarketEvent]) -> PerformanceReport:
        """Deterministically replay ordered market events through the autonomous orchestrator."""
        engine = self.orchestrator
        with engine.capture_replay() as history:
            positions = engine.position_manager._positions
            prior_funding = {key: pos.realized_funding_pnl_quote for key, pos in positions.items()}
            try:
                await engine.start()
                for event in sorted(events, key=self._extract_timestamp):
                    if isinstance(event, NormalizedOrderBook):
                        await engine.handle_orderbook_update(event)
                    elif isinstance(event, FundingRateSnapshot):
                        await engine.handle_funding_update(event)
            finally:
                await engine.stop()

            # Funding is cumulative on each position. Attribute only this run's change.
            funding_changes = [
                pos.model_copy(update={
                    "realized_funding_pnl_quote": pos.realized_funding_pnl_quote
                    - prior_funding.get(key, Decimal("0"))
                })
                for key, pos in positions.items()
            ]
            return PerformanceAnalyzer.analyze(
                opportunities=history.opportunities,
                plans=history.plans,
                hedged_positions=funding_changes,
                initial_capital_usdt=self.initial_capital_usdt,
            )

    @staticmethod
    def _extract_timestamp(event: MarketEvent) -> int:
        if isinstance(event, NormalizedOrderBook):
            return event.local_receipt_timestamp_ms or event.exchange_timestamp_ms or 0
        elif isinstance(event, FundingRateSnapshot):
            return event.local_receipt_timestamp_ms or 0
        return 0
