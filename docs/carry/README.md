# Phase 3 | Can funding pay for the hedge?

**Decision: keep the strategy in simulation.** The seven-day signal never covered its projected cost hurdle. A secondary comparison that traded less often earned 117.17 USDT on 12,000 over 720 days, roughly 0.49% annualized before the opportunity cost of capital. Its final 180 days earned only 12.77 USDT. This is insufficient evidence for live deployment.

![Daily marked P&L for all three rules](equity.svg)

[Rules fixed before scoring](protocol.md) · [Summary](summary.csv) · [Trades](trades.csv) · [By market](routes.csv) · [Forecast checks](rates.csv) · [Capital check](capital.csv) · [Entry dates](windows.csv)

## Experiment

Public data from January 1, 2025 through December 21, 2026 UTC cover 12,960 settled funding observations and 311,040 hourly bars across spot, perpetual and mark prices. Each of six routes has 2,160 settlements at eight-hour intervals. The last 180 days were held out from this funding experiment. Prior research examined some of these spot prices. This is historical validation with common market exposure, not fresh live replication.

Each rule has 12,000 USDT reference capital. Each route buys spot and shorts the same base quantity in a USDT linear perpetual. The quantity is 1,000 divided by the higher opening price, so both notionals are capped at 1,000. This assumes exact simultaneous sizing and fractional units. An isolated 1x collateral model keeps spot gains separate from derivatives cash. Decisions after a settlement use the following hourly open. Trades reset at 180-day boundaries.

| Rule | Completed positions | Funding | Basis P&L | Costs | Net | Final 180 days |
|---|---:|---:|---:|---:|---:|---:|
| Seven-day persistence | 0 | 0 | 0 | 0 | 0 | 0 |
| 3 bp threshold proxy | 3 | +1.66 | +3.04 | 10.58 | −5.88 | 0 |
| Longer hold | 24 | +207.92 | −6.92 | 83.83 | +117.17 | +12.77 |

All amounts are USDT. Each row represents a different strategy. The threshold proxy uses the project's funding and exit settings on hourly data. The paper calculations here are separate from the engine's annualized yield proxy. They do not change its live behavior.

## What drove the results?

* **Seven days was too short at the assumed costs.** The highest rolling seven-day sum was 36.99 bp on Bybit SOL. The forecast had to reach 50 bp there or 49 on Binance, including 15 bp extra. No qualifying signal occurred. Only four individual settlements reached 3 bp. All were on Bybit on February 22, 2025. One occurred during an existing position.
* **Positive rates persisted more often than they reversed.** Averaging the venue and period percentages, BTC had positive funding 79.7% of the time and a positive next rate after a positive rate 86.3% of the time. The same comparison for ETH was 76.2% and 83.6%, and for SOL 60.0% and 72.5%. A repeat-last-week forecast reduced mean absolute weekly error versus zero for BTC (4.19 vs 8.61 bp) and ETH (4.78 vs 7.87 bp). It worsened SOL (9.66 vs 8.72 bp). Forecast windows overlap. Predictability alone did not cover the trading hurdle.
* **Concentration matters.** BTC contributed +102.99, ETH +39.30 and SOL −25.12. Overall the first 360 days earned +112.74, the next 180 lost 8.34 and the last 180 gained 12.77. The first half provided 96% of total profit. Both exchanges share asset risks.
* **Costs matter.** Each spot fill costs 10 bp plus 1 bp modeled friction. Each perpetual fill costs 5 bp on Binance or 5.5 bp on Bybit plus 1 bp friction. Stress at 3 bp friction per fill left +97.73 overall and +7.27 in validation. An optimistic maker sensitivity of 2 bp per fill with no friction produced +181.56 overall. No evidence supports assuming a maker could fill instantly on both legs.
* **Timing matters.** An exploratory sensitivity shifted the 180-day holding window every 30 days. Of 19 heavily overlapping periods, 15 earned positive net P&L, 14 under stress. Net ranged from −20.16 to +71.89. These are dependent windows, not 19 independent trials.

## Risk and verification

For a short, signed funding is quantity times settlement mark times rate. Binance provides the settlement mark. Bybit uses the corresponding hourly mark open as a proxy. Only settlements strictly inside the holding interval count. Basis P&L is quantity times the entry perpetual-minus-spot gap less the exit gap. The audit repriced every trade from exchange timestamps and matched 7,822 signed payments across the alternative simulations. Payments can overlap across models.

At 0.5% assumed maintenance, the simple liquidation threshold per unit equals entry perpetual price plus starting collateral per unit plus cumulative signed funding per unit, divided by 1.005. Exit at the next open when the distance between the mark high and threshold falls to 35% of the threshold or less. Twelve longer holds triggered this guard, including all six validation positions by August 21. The remaining validation interval was cash. Minimum observed distance was 32.17% at 1x and 9.58% for a hypothetical 2x on the same paths. No modeled breach occurred. Actual maintenance tiers, intrahour timing, jumps and liquidation fees can change this materially.

The 2,000-per-route reference assumes fees are covered separately if necessary. The largest gap between required opening cash and a self-financed route balance was 17.50 USDT. Scaling down each longer hold to available cash including opening costs produced +117.17 overall and +12.77 in validation after rounding. This sensitivity assumes unchanged fills and collateral ratios.

The longer hold had 15 winners, 2.70 annualized daily Sharpe, 5.28 profit factor and 0.29% hourly marked drawdown. The final period Sharpe was 1.20. Common entry dates, many idle days, hourly open valuation and only four blocks make risk statistics fragile. Sharpe uses zero cash yield. No return on idle capital, tax, borrowing, exchange failure, stablecoin impairment, order book depth, partial fills or hedge latency is modeled. The 200-trade requirement was missed. The successful comparison is not the primary signal.

## Reproduce

Use Python 3.11+ with NumPy and pandas. In the bundle install requirements.txt and skip the first command. In the repository that first command downloads from public Binance spot and USD-M endpoints and Bybit v5 market endpoints. Use an empty directory for a fresh download.

```bash
python -m scripts.carry_history carry
python -m scripts.carry_study carry
python -m scripts.carry_audit carry
python -m scripts.carry_stress carry
python -m scripts.carry_plot carry
python -m pytest -q tests/unit/test_carry_replay.py
```

No credentials are needed. The bundle includes the source observations, hourly account values, individual settlements and stress windows. The repository keeps the analysis, summary outputs and tests.
