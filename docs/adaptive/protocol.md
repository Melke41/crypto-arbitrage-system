# Phase 2B.3–6 | Frozen historical test

Question: Does adapting hedge ratios and rejecting slow or disrupted spreads improve after-cost P&L? Freeze before scoring. Keep separate from order submission.

## Data and selection

Use 360 days starting 1 January 2026 UTC. Exclude BTC, ETH and SOL, whose 2026 hourly prices were used in Phase 2. Select the top 30 of the remaining original candidates by December 2025 median daily Binance spot USDT turnover. No performance-based replacements. Flag missing data. The pool is retrospective, and this holdout shares broad market conditions with the earlier three-asset work.

Use the preceding 90 days for training, then 30 days for trading, advancing 30 days nine times. Reserve the last three trading blocks as the final 90-day confirmation. No tuning or trading across boundaries. Reuse Phase 2B's alphabetical orientation, Engle–Granger, ADF, positive half-sample slopes, 2–72 hour residual half-life and greedy selection of up to five disjoint pairs. Primary portfolio uses BY q ≤ .05 across 435 pairs per fold. Keep raw p < .05 controls separate.

## Model comparisons

On the same selected pairs compare static OLS, adaptive Kalman, Kalman with Ornstein–Uhlenbeck timing, and all three with a market regime filter. Primary decision is the full model on corrected selections. The raw comparisons only diagnose components. Also report the complete family Bonferroni count.

* Start from OLS on the first 60 training days. Use a log-price random-walk intercept and slope with B centered at its initial mean. Observation variance is initial residual variance R. Initial covariance diagonal is R and 0.01. Add hourly process variances 0.0001 R and 0.000001. Score before updating. Use the latest 720 prior hourly forecast errors for mean and scale, including 30 days of training warm-up.
* Fit an OU process by AR(1) with intercept on those same prior errors. Require 0 < phi < 1 and half-life of 2–72 hours. The expected time for the conditional mean to decay to 0.4 stationary standard deviations must be ≤168 hours. This is not a first-passage probability. Require at least 15 bp estimated remaining after 20 bp round-trip cost on gross exposure. Use OU stationary scale and mean for these variants.
* Regime veto at entry if trailing 24-hour volatility of the current hedge's log returns exceeds twice trailing 30-day volatility, or trailing 72-hour leg return correlation is below 0.30. Use closes through decision time only.
* Require positive slope and a fresh absolute Z crossing from below 2.2 into [2.2,4). Freeze hedge, center and scale at signal for position sizing and exits. No continuous rebalancing. Exit at signed Z ≤0.4, adverse Z ≥4, 168 hours or final block open. Require a reset inside ±0.4 after exit. Execute next open. 1,000 USDT gross per pair divided in ratio 1 to beta, 5,000 starting capital. Charge both legs on entry and exit at 10 bp each, also 1 and 12 bp sensitivities. No leverage increase or compounding.
* Keep prior targets of positive stressed net, daily annualized Sharpe above 1.5, profit factor above 1.3, drawdown below 15%, 200 completed trades and positive final validation. A failed gate means no deployment. Estimates exclude borrowing, queue effects, latency, slippage beyond the stress assumption and actual short availability.

## Availability amendment before scoring

The first request for 360 days failed because 26 December 2026 UTC is incomplete. Use 359 full days through 25 December. Shorten only the last test block to 29 days and the final confirmation to 89 days. All fitting and decision rules remain unchanged.

The Binance TONUSDT series ends at 02 UTC on 30 June. Keep it when all training prices exist. Omit it from later formation sets with missing training bars, leaving 29 assets. Use BY over available hypotheses per fold. Keep the all-looks Bonferroni denominator at 3,915. Do not replace TON, interpolate, or drop any selected trade after observing performance. Halt for exposure review if a selected pair has missing prices.
