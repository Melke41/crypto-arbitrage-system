# Crypto Arbitrage System

How much of a quoted price difference survives order book depth, latency and fees? This Python project uses public market data to test spot arbitrage, pairs trading and funding strategies.

**Paper execution only.** The main CLI rejects live trading modes. No exchange credentials are needed. All performance figures below come from historical tests or simulated execution.

## Start here

- [Run the BTC/USDT paper engine](PAPER.md) with Binance and Kraken. The guide covers installation, feed health, recording and replay.
- [Record and replay four strategies](docs/four_strategy_paper.md) using public Binance and OKX data.
- [Inspect the four-exchange liquidity comparison](venue-results.txt) or read the [sampling code](venues.py). The counts are observations at repeated intervals, not independent trades.

## Research results

| Question | Finding |
| --- | --- |
| [Do weekly hedge ratios help?](docs/phase2.md) | Weekly refitting reduced net losses by 48.8%. Both models lost money before fees. |
| [Which of 435 pairs passed the statistical screen?](docs/phase2b/README.md) | None met the prespecified multiple-testing requirement. Relaxing it produced 29 trades and a loss of 161.16 USDT. |
| [Did adaptive hedging generalize?](docs/adaptive/README.md) | The primary model took no trades in the reserved 89 days. Its validation was inconclusive. |
| [Could funding cover a spot hedge?](docs/carry/README.md) | The primary rule never traded. A secondary comparison earned 117.17 USDT on 12,000 over 720 days before opportunity costs. |
| [Could one perpetual hedge another?](docs/cross_funding/README.md) | The strict screen admitted one losing trade. Trading the six largest gaps weekly lost 478.47 USDT over 294 trades. |

The studies use different time periods, fee assumptions and trade sizes. Each report explains its own sample and limitations. The results do not establish a reliable live trading edge.

## Check the accounting

The [trade ledger](docs/cross_funding/trades.csv) and [venue-level audit](docs/cross_funding/audit.csv) show how price changes, funding payments and fees contribute to each result. The [audit script](scripts/cross_funding_audit.py) recalculates the totals from the original venue files.

After installing the dependencies in the [paper guide](PAPER.md), run the offline test suite from the repository root.

```bash
EXECUTION_MODE=PAPER python -m pytest -q tests/unit tests/simulation benchmarks
```

The [original development tracker](docs/DEVELOPMENT_STATUS.md) records earlier engineering milestones. The paper guide and linked reports describe the supported workflows.

[Archived architecture and deployment notes](https://github.com/Melke41/crypto-arbitrage-system/blob/8cf393e38bb703634e8037df5c050898da4fbded/README.md) are retained for historical reference. Live deployment instructions in that version are obsolete.
