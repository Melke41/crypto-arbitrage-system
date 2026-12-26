# Phase 3 | Funding and basis research protocol

Freeze before computing outcomes. Test historical spot purchases paired with an equal base quantity short in the same venue's linear USDT perpetual. Use BTC, ETH and SOL on Binance and Bybit, public hourly spot, perpetual and mark bars plus realized funding. No live orders, leverage borrowing or venue transfers. This tests funding signals separately from earlier pairs research. Some spot histories overlap earlier work.

Use 720 days from 1 January 2025 UTC. Four consecutive 180-day blocks, with the first two for characterization, third for comparison and fourth for held-out confirmation. Freeze all rules across blocks. Close positions at each final hourly open. No parameter optimization. Carry past rate observations forward, never positions. Evaluate 6 separate 2,000 USDT allocations (1,000 spot plus about 1,000 isolated collateral) per strategy on a fixed 12,000 USDT reference account. Fees come from strategy cash. Report returns on that capital and disclose any allocation overrun.

## Alternatives

* Primary persistence strategy. One hour after a published settlement, require the latest rate to be positive, at least seven full days of history and the sum of realized rates in the trailing 168 hours to cover estimated round-trip taker costs, one basis point friction per fill and 15 bp extra. Forecast the next seven days by repeating the previous seven. Assume no basis gain at entry. Hold 168 hours or until the trailing 24-hour sum becomes nonpositive at a decision. Require a full seven days remaining in the block to open.
* Threshold comparator. Use the existing 3 bp per eight-hour entry threshold on the last settlement, normalized by interval. Hold at most seven days. Exit on a nonpositive rate or mark/spot basis at or below 2 bp, checked on the last closed bar at settlement decisions. Apply the same remaining-time rule. This is an hourly proxy for the configured engine.
* Passive comparison. Enter at hour 1 of each block, exit at its last open or on collateral guard. No re-entry until next block. This isolates the effect of trading less often.

## Accounting

Signal after settlement, trade at the following hourly open. Negative funding debits the short. Only settlements after entry and before exit count, using Binance settlement mark or a mark-open proxy. Net equals spot gain plus short gain plus funding less all four costs. Charge spot 10 bp per side, perpetual 5 bp Binance or 5.5 bp Bybit, plus 1 bp friction per fill. Compare hypothetical maker costs (2 bp spot and 2 bp perpetual, no friction, optimistic immediate fills) and stressed taker costs (3 bp friction per fill). Same trade paths for all sensitivities. No personal fee tier assumed.

Screen isolated short margin at 1x and counterfactual 2x. Assume 0.5% maintenance and credit signed funding to isolated collateral. Estimate distance from each hourly mark high to the simplified liquidation level as a fraction of that level. Exit at the next open after distance falls to 35% or less at 1x. Flag maintenance breaches and treat affected returns as unreliable. No intrabar guarantee, exchange-specific liquidation tiers, partial fills, insurance, tax, custody losses or cash yield modeled.

Report funding persistence, directional reversals, prediction error versus zero, basis contribution, turnover, costs, drawdown, annualized daily Sharpe, trade profit factor, exposure, and held-out performance. Keep prior deployment requirements including 200 trades, Sharpe above 1.5, profit factor above 1.3, drawdown under 15%, positive stressed and held-out P&L. Secondary models remain exploratory.
