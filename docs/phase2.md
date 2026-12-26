# Phase 2 | Do weekly hedge ratios improve mean reversion?

**Keep the dynamic model in research.** Weekly refits cut simulated net losses by 48.8% compared with fixed coefficients. Both models lost before fees. The cointegration screen left only three trades, too few to judge its profitability.

## Results in USDT

| Model | Trades | Gross | Net at 10 bp | Net at 1 bp | Net at 12 bp |
|---|---:|---:|---:|---:|---:|
| Fixed | 41 | −505.06 | −586.77 | −513.23 | −603.11 |
| Weekly OLS | 58 | −184.14 | −300.16 | −195.74 | −323.37 |
| Weekly OLS with screen | 3 | −22.58 | −28.66 | −23.18 | −29.88 |

The three models are alternatives. Each row sums simulated cash flows across two pairs. Positions may overlap. The screened model mostly stayed in cash. Its smaller total loss does not imply better performance per trade.

**Where the losses came from.** Of 58 weekly OLS trades, 25 hit the stop (−368.81 net), 32 closed at the weekly boundary (+52.18), and one reached the reversion target (+16.47). Most trades never reached the target within the allowed time. In an exploratory follow-up, blocking repeat entries within each week until the spread returned to the exit band reduced trades to 38. Gross P&L worsened to −198.75, while lower fees improved net P&L to −274.55. This follow-up used the same data.

## Method

The input contains 8,736 consecutive hourly Binance spot candles per symbol (BTCUSDT, ETHUSDT, SOLUSDT), 26 December 2025 through 24 December 2026 UTC. The first 13 weeks initialize the fits. The remaining 39 weeks start 27 March 2026. Each Friday, the study uses only the immediately preceding 2,184 closes and holds parameters fixed for the next 168 bars.

The model estimates log A = intercept + beta × log B + residual. The fixed comparator uses the project's ETH/BTC and SOL/ETH coefficients 0.055 and 0.065, with the same calibration window for residual mean and standard deviation. The median fitted slopes were 1.258 and 0.859. Log slopes measure relative percentage exposure. A raw price ratio has different units. With 1,000 USDT gross at entry, the two absolute leg notionals are 1,000/(1+beta) and 1,000×beta/(1+beta). This changes directional exposure as well as timing.

The screen requires positive beta, ADF level p above 0.05 and first-difference p below 0.05 for both logs, and Engle–Granger p below 0.025. Both tests use an intercept and 24 fixed lags. The cutoff adjusts for two pairs each week. It does not adjust for repeated weekly looks. Overlapping training windows are dependent. Only one ETH/BTC week and two SOL/ETH weeks passed. These diagnostics cannot establish a persistent relationship.

A close with 2.2 ≤ |Z| < 4 triggers a hypothetical position against the deviation at the next hourly open. The first close reaching or crossing the signed 0.4 target or adverse 4 stop triggers exit at the next open. Positions still open are closed at the final hourly open of that week. No entries on that last open. Fees apply to actual turnover on both legs at entry and exit. Fractional quantities, short availability and immediate fills at printed opens are assumed. No borrowing, queue, bid/ask, latency, liquidation or depth model is included. The 12 bp scenario adds 2 bp per fill to the baseline as a friction sensitivity.

This hourly signal experiment isolates hedge estimation. It omits the live strategy's half-life and 15 bp expected-edge gates. It cannot estimate live engine returns. The next research question is whether a spread's estimated reversion time fits the holding period. Evaluate a predeclared rule on a separate period before changing execution.

## Reproduce offline

From the bundle root with Python 3.12, install the included requirements. The folder contains the original input, all fits, individual trades, summarized outcomes and the reset sensitivity. To rebuild, run the following commands.

```bash
python -m pip install -r requirements.txt
OPENBLAS_NUM_THREADS=1 python -m scripts.phase2 phase2
OPENBLAS_NUM_THREADS=1 python -m scripts.phase2 phase2 --require-reset
OPENBLAS_NUM_THREADS=1 python -m pytest -q tests/unit/test_phase2.py
```

To refresh only the public data, run `python -m scripts.pair_history 2026-12-25 fresh.csv`. The date is exclusive. The repository research dependency is optional. No trading account is accessed.
