# Phase 2B.3–6 | Adaptive pairs validation

**Decision: keep the strategy in paper research.** The main model made 20.27 USDT on two simulated trades. It had zero trades in the reserved 89 days, so its validation was inconclusive. With looser pair selection it lost 142.61 USDT in those 89 days. The simpler fixed model made more on the strict screen, but four trades cannot establish superiority.

[Rules frozen before scoring](protocol.md) · [Asset ranking](liquidity.csv) · [Pair screens](screens.csv) · [Signal filters](filters.csv) · [Trade ledger](trades.csv) · [Hourly equity](equity.csv) · [All metrics](summary.csv)

## Main experiment

Each portfolio started with 5,000 USDT, used 1,000 gross per pair and paid 10 basis points on each leg at both entry and exit. P&L below is in USDT. Rows are alternative portfolios on the same candidates. Do not add them together.

| Strict selection | Trades | First 180 days | Final 89 days | Total | Net at 12 bp |
|---|---:|---:|---:|---:|---:|
| Static regression | 4 | −12.66 | +92.45 | +79.79 | +78.22 |
| Kalman | 2 | +13.80 | 0.00 | +13.80 | +13.01 |
| Kalman and OU | 2 | +20.27 | 0.00 | +20.27 | +19.46 |
| Full model including regime filter | 2 | +20.27 | 0.00 | +20.27 | +19.46 |

Of 3,770 pair-window tests, 337 had raw p below .05, nine survived the per-window Benjamini–Yekutieli correction, and only two passed the structural requirements as well. Two tests passed a separate Bonferroni check across the planned family of 3,915. Neither passed all structural requirements.

* **BNB/CRV** supplied both strict adaptive trades, a loss of 15.88 and a gain of 36.14 USDT. One winner accounts for the entire positive result.
* **FIL/NEAR** qualified for the period beginning September 28. Its largest absolute adaptive OU score was 1.78, below the entry level of 2.2. The static model traded three times for +92.45. This is a cost of adaptation in this sample. A changing reference price can absorb deviations that a fixed hedge would trade.

The strict full model's annualized daily Sharpe was 0.875, profit factor 2.28 and hourly maximum drawdown 0.57%. The last two metrics look favorable largely because of tiny exposure. The model missed the 200-trade minimum, 1.5 Sharpe hurdle and positive validation requirement. Zero activity leaves validation Sharpe and profit factor undefined.

## Exploratory comparison

Relax only the multiple-testing criterion to raw p below .05. The control helps explain which components mattered. It cannot replace the primary test.

| Relaxed selection | Trades | First 180 days | Final 89 days | Total | Net at 12 bp |
|---|---:|---:|---:|---:|---:|
| Static regression | 38 | −279.36 | −80.06 | −359.42 | −374.54 |
| Kalman | 60 | −42.56 | −153.19 | −195.75 | −219.63 |
| Kalman and OU | 54 | −28.34 | −166.48 | −194.82 | −216.29 |
| Full model including regime filter | 50 | +44.62 | −142.61 | −97.99 | −117.87 |

![Exploratory equity with validation period shaded](equity.svg)

The full model had 23 winners in 50 trades, a profit factor of 0.84, Sharpe of −0.47 and maximum drawdown of 5.48%. Gross P&L was +1.40 USDT against 99.39 of modeled fees. Even at 1 bp the total was −8.54. The implied break-even fee was roughly 0.14 bp per fill before any other frictions.

During validation the full model lost 101.42 **before fees**. Twelve stop exits cost 258.48 after fees, six target exits earned 143.01, and three timeouts lost 27.14. Only seven of 21 trades won. Reducing fees would not have fixed that period.

## What changed

1. A Kalman filter estimates intercept and hedge slope using prior observations. Every new signal uses the prediction before the current close updates the state. Once a position opens, its quantities, center and scale remain fixed so changing parameters cannot produce an artificial exit.
2. The Ornstein–Uhlenbeck model estimates how quickly the conditional mean of forecast errors approaches the exit band. It does not estimate the probability of actually hitting it. Median estimated decay time at the 50 exploratory entries was 49.8 hours. Only 19 reached the target. The timing and cost checks rejected zero otherwise eligible crossings in the full version. OU still changes the score and therefore entry times.
3. A volatility and correlation veto rejected 21 of 71 potential exploratory entries. The filter improved aggregate P&L versus OU alone, but it did not deliver a positive validation result. Filter counts depend on earlier positions and resets. They are not a list of 21 independent trades that would otherwise have executed.
4. Nine chronological tests used 90 trailing days per fit. Validation ran September 28 through December 25, 2026 UTC. The last three folds were scored without tuning. Rolling windows use previously observed bars, including earlier validation observations, and overlap. This is historical walk-forward evidence, not independent live replication.

## Scope and verification

The study used 254,187 hourly Binance spot bars. The top 30 by December 2025 median daily USDT volume came from 44 candidates, excluding BTC, ETH and SOL because prior research used those 2026 prices. The candidate list is retrospective. Market-wide conditions still overlap earlier work. TON/USDT ends June 30 at 02 UTC. All four complete training windows with TON covered 435 pairs, the five subsequent windows covered 406 each. No selected position required missing prices. December 26 was incomplete and excluded before scoring.

Open-price fills, fractional sizing and short availability are assumptions. Funding, borrow fees, actual depth, latency and intrahour losses are not modeled. Each period's standalone risk statistics start at 5,000 USDT. The aggregate curve carries P&L forward. An independent calculation reconstructed each leg from original open prices, checked selection, overlap and holding limits, and reconciled 6,456 hourly marks for each of eight portfolios.

## Reproduce

From the research bundle root install requirements.txt. From the repository use its research and dev extras and fetch the data first with `python -m scripts.adaptive_history adaptive`. The bundle already includes the inputs. The first command below recomputes all folds. The second separately verifies the exported trades and marked equity.

```bash
OPENBLAS_NUM_THREADS=1 python -m scripts.adaptive_study adaptive
python -m scripts.adaptive_audit adaptive
python -m pytest -q tests/unit/test_adaptive.py
```

No trading credentials or order client are used. Keep the parameters frozen if collecting further paper observations. The test period has now been examined and cannot serve as a fresh holdout for new parameter choices.
