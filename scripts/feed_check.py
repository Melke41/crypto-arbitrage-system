"""Collect a timed, credential-free paper-feed diagnostic. Run as python -m scripts.feed_check."""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import time

from config.settings import SystemSettings
from src.main import ArbitrageSystemOrchestrator
from src.market_data.public_spot import PaperFeed


async def run(seconds):
    engine = ArbitrageSystemOrchestrator(settings=SystemSettings(execution_mode="PAPER"))
    feed = engine.public_feed = PaperFeed(engine)
    await engine.start()
    start = time.monotonic()
    result = dict(
        start_utc=datetime.now(timezone.utc).isoformat(),
        samples=0,
        fresh_samples=0,
        max_age_ms=engine.settings.max_data_age_ms,
        min_net_bps=str(engine.settings.strategy_1.min_net_edge_bps),
        target_usdt=str(engine.settings.strategy_1.max_notional_usdt),
    )
    try:
        feed.start()
        for _ in range(seconds):
            await asyncio.sleep(1)
            status = engine.get_health_status()
            result["samples"] += 1
            result["fresh_samples"] += int(status["quotes_fresh"])
        result.update(elapsed_seconds=round(time.monotonic() - start, 2), final=status)
        print(json.dumps(result, indent=2))
        return (
            all(row["updates"] for row in status["feeds"].values())
            and status["cross_exchange"].get("fresh_pairs", 0) > 0
        )
    finally:
        await feed.stop()
        await engine.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=90)
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("Choose a positive duration")
    raise SystemExit(0 if asyncio.run(run(args.seconds)) else 1)
