"""Unit tests for PerformanceAnalyzer, ReportGenerator, and Dashboard helper functions."""

from decimal import Decimal
import pytest

from dashboard.app import (
    build_dashboard_state,
    format_execution_log,
    format_opportunity_table,
    format_portfolio_summary,
)
from src.analytics.performance import (
    PerformanceAnalyzer,
    PerformanceReport,
)
from src.analytics.reporting import ReportGenerator
from src.core.models import (
    ArbitrageOpportunity,
    ExecutionLegState,
    ExecutionOrder,
    ExecutionPlan,
    ExecutionPlanStatus,
    HedgedPosition,
    HedgedPositionStatus,
    InstrumentType,
    OpportunityLifecycleState,
    OrderSide,
    PositionLeg,
    StrategyType,
)


@pytest.fixture
def sample_plans() -> list[ExecutionPlan]:
    # 3 winning trades (+10, +15, +25) and 1 unwound/losing trade (-10)
    p1 = ExecutionPlan(
        plan_id="p1",
        opportunity_id="o1",
        strategy_type=StrategyType.CROSS_EXCHANGE,
        status=ExecutionPlanStatus.COMPLETED,
        target_notional=Decimal("1000.0"),
        realized_pnl=Decimal("10.0"),
    )
    p2 = ExecutionPlan(
        plan_id="p2",
        opportunity_id="o2",
        strategy_type=StrategyType.TRIANGULAR,
        status=ExecutionPlanStatus.COMPLETED,
        target_notional=Decimal("1000.0"),
        realized_pnl=Decimal("15.0"),
    )
    p3 = ExecutionPlan(
        plan_id="p3",
        opportunity_id="o3",
        strategy_type=StrategyType.CROSS_EXCHANGE,
        status=ExecutionPlanStatus.COMPLETED,
        target_notional=Decimal("1000.0"),
        realized_pnl=Decimal("25.0"),
    )
    p4 = ExecutionPlan(
        plan_id="p4",
        opportunity_id="o4",
        strategy_type=StrategyType.CROSS_EXCHANGE,
        status=ExecutionPlanStatus.UNWOUND,
        target_notional=Decimal("1000.0"),
        realized_pnl=Decimal("-10.0"),
    )
    return [p1, p2, p3, p4]


@pytest.fixture
def sample_opportunities() -> list[ArbitrageOpportunity]:
    o1 = ArbitrageOpportunity(
        id="o1",
        strategy_type=StrategyType.CROSS_EXCHANGE,
        lifecycle_state=OpportunityLifecycleState.EXECUTABLE_OPPORTUNITY,
        symbol_legs=["BTC/USDT", "BTC/USDT"],
        legs=[],
        gross_edge_bps=Decimal("30.0"),
        net_edge_bps=Decimal("18.0"),
        target_notional=Decimal("1000.0"),
        expected_net_profit=Decimal("1.8"),
    )
    o2 = ArbitrageOpportunity(
        id="o2",
        strategy_type=StrategyType.TRIANGULAR,
        lifecycle_state=OpportunityLifecycleState.EXECUTABLE_OPPORTUNITY,
        symbol_legs=["USDT", "BTC", "ETH", "USDT"],
        legs=[],
        gross_edge_bps=Decimal("20.0"),
        net_edge_bps=Decimal("12.0"),
        target_notional=Decimal("1000.0"),
        expected_net_profit=Decimal("1.2"),
    )
    o_theo = ArbitrageOpportunity(
        id="o_theo",
        strategy_type=StrategyType.CROSS_EXCHANGE,
        lifecycle_state=OpportunityLifecycleState.THEORETICAL_OPPORTUNITY,
        symbol_legs=["BTC/USDT", "BTC/USDT"],
        legs=[],
        gross_edge_bps=Decimal("5.0"),
        net_edge_bps=Decimal("-2.0"),
        target_notional=Decimal("1000.0"),
        expected_net_profit=Decimal("-0.2"),
    )
    return [o1, o2, o_theo]


def test_performance_analyzer_metrics(sample_plans, sample_opportunities):
    report = PerformanceAnalyzer.analyze(
        opportunities=sample_opportunities,
        plans=sample_plans,
        initial_capital_usdt=Decimal("20000.0"),
    )

    # 1. PnL check: 10 + 15 + 25 - 10 = 40 USDT
    assert report.overall_pnl.net_realized_profit == Decimal("40.0")
    assert report.final_equity_usdt == Decimal("20040.0")

    # 2. Risk Metrics: 3 wins, 1 loss -> Win Rate 75%
    assert report.risk_metrics.total_trades == 4
    assert report.risk_metrics.winning_trades == 3
    assert report.risk_metrics.losing_trades == 1
    assert report.risk_metrics.win_rate_pct == Decimal("75.0")

    # Profit Factor: (10 + 15 + 25) / 10 = 50 / 10 = 5.0
    assert report.risk_metrics.profit_factor == Decimal("5.0")

    # Funnel: 1 theoretical, 2 executable, 4 approved plans, 3 completed, 1 unwound -> 25% failure rate
    assert report.funnel.total_theoretical_detected == 1
    assert report.funnel.total_executable_detected == 2
    assert report.funnel.total_completed_plans == 3
    assert report.funnel.total_unwound_or_failed_plans == 1
    assert report.funnel.execution_failure_rate_pct == Decimal("25.0")

    # Strategy breakdown
    assert "CROSS_EXCHANGE" in report.strategy_breakdown
    assert "TRIANGULAR" in report.strategy_breakdown
    assert report.strategy_breakdown["TRIANGULAR"].net_pnl_usdt == Decimal("15.0")
    assert report.strategy_breakdown["CROSS_EXCHANGE"].net_pnl_usdt == Decimal("25.0")  # 10 + 25 - 10


def test_report_generator_markdown_and_json(sample_plans, sample_opportunities):
    report = PerformanceAnalyzer.analyze(
        opportunities=sample_opportunities,
        plans=sample_plans,
    )

    # 1. Markdown Report
    md = ReportGenerator.generate_markdown_report(report)
    assert "# Quantitative Strategy Performance & Execution Report" in md
    assert "Net Realized Profit" in md
    assert "CROSS_EXCHANGE" in md
    assert "TRIANGULAR" in md

    # 2. JSON Report
    json_data = ReportGenerator.generate_json_report(report)
    assert isinstance(json_data, dict)
    assert "overall_pnl" in json_data
    assert "funnel" in json_data
    assert "risk_metrics" in json_data
    assert json_data["overall_pnl"]["net_realized_profit"] == "40.0"


def test_dashboard_helper_functions():
    health = {
        "status": "HEALTHY",
        "execution_mode": "PAPER",
        "kill_switch_active": False,
        "persistence_queue_depth": {"critical_queue": 0, "telemetry_queue": 10},
    }
    portfolio = {
        "balances": [{"exchange": "BINANCE", "asset": "USDT", "free": "10000", "locked": "0", "total": "10000"}],
        "skew": {"USDT": {"BINANCE": 60.0, "KRAKEN": 40.0}},
        "open_positions": [],
    }
    opps = [{"id": "opp1", "strategy_type": "CROSS_EXCHANGE", "lifecycle_state": "EXECUTABLE_OPPORTUNITY", "net_edge_bps": "20.0"}]
    execs = [{"plan_id": "p1", "strategy_type": "CROSS_EXCHANGE", "status": "COMPLETED", "realized_pnl": "5.0"}]

    # 1. State build
    state = build_dashboard_state(health, portfolio, opps, execs)
    assert state["status"] == "HEALTHY"
    assert state["execution_mode"] == "PAPER"
    assert state["opportunities_count"] == 1
    assert state["executions_count"] == 1

    # 2. Portfolio table format
    df_bal, skew, pos = format_portfolio_summary(portfolio)
    assert len(df_bal) == 1
    assert "asset" in df_bal.columns
    assert "USDT" in skew

    # 3. Opportunity table format
    df_opp = format_opportunity_table(opps)
    assert len(df_opp) == 1
    assert "net_bps" in df_opp.columns

    # 4. Execution log format
    df_exec = format_execution_log(execs)
    assert len(df_exec) == 1
    assert "realized_pnl" in df_exec.columns


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [499, 500, 501, 1000])
async def test_full_replay_history(count, sample_opportunities, sample_plans):
    """Drive both recording sites with deterministic strategy and execution outputs."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock, patch

    from src.analytics.backtester import HistoricalReplayBacktester
    from src.core.models import ExchangeId, NormalizedOrderBook

    replay = HistoricalReplayBacktester()
    engine = replay.orchestrator
    engine.persistence_writer = AsyncMock()
    book = NormalizedOrderBook(exchange=ExchangeId.KRAKEN, symbol="BTC/USDT")
    opps = [sample_opportunities[0].model_copy(update={"id": str(i)}) for i in range(count)]
    plans = [sample_plans[0].model_copy(update={
        "opportunity_id": str(i), "plan_id": str(i),
        "realized_pnl": Decimal(-100 if i == 0 else 1),
    }) for i in range(count)]
    engine.cross_exchange_strategy.process_orderbook_update = AsyncMock(return_value=opps)
    engine.funding_basis_strategy.process_orderbook_update = AsyncMock(return_value=[])
    engine.stat_arb_strategy.process_orderbook_update = AsyncMock(return_value=[])
    engine.opportunity_evaluator.evaluate_and_emit = AsyncMock(side_effect=opps)
    engine.risk_manager.evaluate_opportunity = AsyncMock(return_value=SimpleNamespace(is_approved=True))
    engine._build_execution_plan = Mock(side_effect=plans)
    engine.executor.execute_plan = AsyncMock(side_effect=plans)
    with patch.object(PerformanceAnalyzer, "analyze", wraps=PerformanceAnalyzer.analyze) as analyze:
        report = await replay.run([book])
        inputs = analyze.call_args.kwargs
    assert report.funnel.total_completed_plans == count
    assert report.funnel.total_executable_detected == count
    assert report.overall_pnl.net_realized_profit == count - 101
    assert [p.plan_id for p in inputs["plans"]] == [str(i) for i in range(count)]
    assert [o.id for o in inputs["opportunities"]] == [str(i) for i in range(count)]
    assert len(engine._recent_executions) == len(engine._recent_opportunities) == min(count, 500)
    empty = await replay.run([])
    assert empty.funnel.total_completed_plans == empty.funnel.total_executable_detected == 0
    assert empty.overall_pnl.net_realized_profit == 0


@pytest.mark.asyncio
async def test_replay_exception_releases_history_and_excludes_prior_funding():
    from unittest.mock import AsyncMock

    from src.analytics.backtester import HistoricalReplayBacktester
    from src.core.models import ExchangeId, NormalizedOrderBook

    replay = HistoricalReplayBacktester()
    engine = replay.orchestrator
    engine.persistence_writer = AsyncMock()
    engine.position_manager._positions["old"] = HedgedPosition.model_construct(
        realized_funding_pnl_quote=Decimal("12")
    )
    engine.handle_orderbook_update = AsyncMock(side_effect=ValueError("bad tick"))
    with pytest.raises(ValueError, match="bad tick"):
        await replay.run([NormalizedOrderBook(exchange=ExchangeId.KRAKEN, symbol="BTC/USDT")])
    assert not engine._running
    assert engine._replay_history is None
    assert (await replay.run([])).overall_pnl.net_realized_profit == 0
