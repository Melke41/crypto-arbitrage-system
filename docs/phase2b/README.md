# Do 435 crypto pairs offer a reliable mean-reversion trade?

**Keep this strategy in research.** Across three selection dates, no pair met the prespecified multiple-testing requirement. The primary portfolio stayed in cash. Relaxing that requirement produced 29 simulated trades and lost 161.16 USDT on 5,000 USDT of starting capital. No real orders were placed.

[Study rules](../phase2b_protocol.md) · [All 1,305 pair tests](screen.csv) · [Next-period tests](persistence.csv) · [Trades](trades.csv) · [Portfolio results](summary.csv) · [Hourly equity](equity.csv)

## Which relationships lasted?

We ranked [47 candidates](liquidity.csv) by median daily Binance spot volume quoted in USDT during December 2024. The 30th asset, FIL, traded a median 70.11 million USDT per day. This is a historical liquidity measure. It says little about depth, spread or actual short availability. The retrospective pool may exclude failed or delisted assets.

Each row below uses the previous 90 days to select pairs, then scores them on the next 90 days. All dates are UTC in 2025. Results use 259,200 hourly candles across 30 assets. The final 90 days were reserved before scoring. The original rules are preserved in commit 9f15199.

| Trading period | Raw p < .05 | Also passed structural checks | Passed BY correction | Exploratory picks | Trades | Gross USDT | Net USDT |
|---|---:|---:|---:|---:|---:|---:|---:|
| Apr 1 – Jun 29 | 56 | 50 | 0 | 5 | 6 | −26.35 | −38.17 |
| Jun 30 – Sep 27 | 19 | 16 | 0 | 5 | 10 | −81.40 | −102.11 |
| Sep 28 – Dec 26 | 19 | 10 | 0 | 4 | 13 | +5.15 | −20.88 |

The last four columns refer only to the exploratory comparison. It selected at most five non-overlapping pairs per period. There were 94 raw passes across 88 distinct pairs. Only six pairs passed twice and none passed all three times. A naive 5% cutoff can produce about 22 apparent hits per 435 tests even if every null hypothesis is true and the p-values are valid. That is a reference point, not an estimate of which pairs are false discoveries.

The lowest raw Engle–Granger p-value was 0.000145 for SUI/UNI in the first training period. The Benjamini–Yekutieli adjusted value was 0.421. No pair passed even before adding the structural filters to the corrected tests. No pair met the all-looks Bonferroni threshold either. These conservative tests can miss real relationships.

As an additional diagnostic after scoring, we re-estimated the relationship on each selected pair's following 90 days. **0 of 14** repeated a raw p below .05. SUI/UNI earned 49.27 USDT in simulation yet its next-period p was 0.842. A profitable trade is weak evidence of a persistent relationship. Next-period tests never affected selection.

## Why the comparison lost money

The 15 winners averaged +31.69 USDT and the 14 losses averaged −45.47. Eight target exits gained 360.25 USDT in total, eleven stops lost 566.48, and ten time or block exits contributed +45.08. All numbers include 10 bp per fill. The fixed 1,000 USDT gross per position is split across legs in proportion to 1 and the estimated log-price slope. No compounding.

| Exploratory metric | Observed | Research target |
|---|---:|---:|
| Completed trades | 29 | 200 or more |
| Net at 12 bp per fill | −172.87 USDT | Positive |
| Annualized daily Sharpe | −0.72 | Above 1.5 |
| Profit factor | 0.75 | Above 1.3 |
| Hourly maximum drawdown | 5.32% | Below 15% |
| Final period net at 10 bp | −20.88 USDT | Positive |

A lower fee alone did not rescue the result. Gross was −102.60 USDT. At 1 bp per fill the full result was −108.45, although the final period alone earned +2.54. At 10 bp the three BONK/FIL stops cost 167.78 USDT. Omitting that pair after seeing the outcome would turn the loss into +6.62 USDT. That would be hindsight selection. We retained every trade.

A post-study [sensitivity check](resampling.csv) sampled circular blocks of 7, 14 and 28 consecutive days from the exploratory portfolio's daily equity changes, with 10,000 draws of 270 days per setting. The central 95% range using 14-day blocks was −670 to +334 USDT. All three ranges include zero. Resampling assumes comparable regimes and holds the observed selection process fixed. It is neither a forecast nor independent validation.

## Decision and limitations

The primary portfolio has no trades, so its Sharpe and profit factor are undefined. The comparison missed every target except drawdown. The data do not support deployment or a claim that all crypto arbitrage is unprofitable. This study covers hourly spot pairs only. Revisit pair stability before tuning execution. A future test could require the same relation in two successive non-overlapping training windows and reserve a new period for scoring. These data are now used.

The simulation assumes simultaneous hourly open fills, fractional sizes and the ability to short spot. Borrow costs, funding, impact, latency, slippage beyond the flat cost scenarios, and exchange limits are omitted. Hourly marks can miss intrahour losses. Regression orientation is fixed alphabetically. Tests on overlapping assets are dependent, and the last trading period is one historical regime.

## Reproduce

From the project root, use a Python environment with the research extra. In the downloadable bundle, install requirements.txt and skip the first command because the data are included.

```bash
python -m scripts.universe_history phase2b
OPENBLAS_NUM_THREADS=1 python -m scripts.phase2b phase2b
OPENBLAS_NUM_THREADS=1 python -m pytest -q tests/unit/test_phase2b.py
```

The downloader saves 364 days starting January 1. Only the first 360 are used. To fetch again use a new folder. Each block summary starts at 5,000 USDT for standalone risk metrics. The combined curve carries realized gains and losses across blocks.
