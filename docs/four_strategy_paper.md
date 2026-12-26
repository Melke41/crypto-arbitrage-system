# Binance and OKX paper experiment

Use this to record public snapshots and screen all four strategies offline. The scripts never instantiate a trading client, read account credentials or submit orders. The ordinary BTC paper CLI still defaults to Binance and Kraken. OKX support here covers market data and offline strategy evaluation only.

## Run from the repository root

Use the project's Python 3.11+ environment. Use a fresh directory for each recording. The recorder exclusively creates its output file.

```bash
mkdir run01
python -m scripts.four_markets > run01/filters.json
python -m scripts.capture_four run01/books.gz 930
python -m scripts.replay_four run01/books.gz run01/filters.json > run01/results.json
```

The extra 30 seconds allow for startup and the first packet beyond the analysis boundary. The replay uses the first 900 seconds from receipt of the first packet. It raises an error if the recording ends early. Use `--seconds` for a different window. For a cost sensitivity run, add `--spot-bp 1 --swap-bp 1` to the replay command. This is a hypothetical fee scenario. No personal fee tier is retrieved.

## Interpret the output

Check `coverage` first. A false value means there was no usable evaluation on that route. Inspect the counts as an additional check on sparse coverage. Events are full snapshots, and repeated opportunities can refer to the same quote. Times are local receipt times expressed in UTC. The two venues do not supply a common matching-engine clock. These simulations omit network latency after detection, fill priority, rebalancing, borrowing and failed hedge costs. They cannot establish attainable profits.

* The baseline assumes 10 bp per spot fill and 5 bp per perpetual fill. Size and price increments come from the saved public instrument filters. OKX swap contracts are converted to BTC with the downloaded contract multiplier. Binance publishes ten levels and OKX five. Non-advancing snapshots are skipped. Empty, invalid or crossed snapshots and disconnected books are discarded. The freshness limit is 250 ms per book at the moment of evaluation.
* Cross-exchange checks both directions of BTC, ETH and SOL against USDT at a 1,000 USDT target. Only positive displayed spreads go through size filters and the depth walk. The minimum net edge is 15 bp. A missing best net value means no positive quote could be priced at size.
* Triangles start with 1,000 USDT and traverse BTC and ETH in both orders, separately per exchange. Each leg uses available depth, rounds quantity down and removes fees. Unspent dust is excluded from final USDT. The threshold is 10 bp net. The best quote field uses the three actual top prices before costs and rounding.
* Funding checks OKX long BTC spot and short BTC linear swap. The mark and rate must be at most 1 and 120 seconds old respectively, and the payment time must be in the future. The strategy requires 3 bp per eight hours and 15% annualized. The diagnostic uses one projected payment plus entry basis assuming complete convergence and deducts estimated entry and exit fees. Annualized yield is never counted as a cash payment in this report. It does not simulate settlement, liquidation or future basis changes. The separate standard engine still uses an annualized proxy.
* Statistical arbitrage evaluates ETH vs BTC and SOL vs ETH separately on each venue, using USDT books. A one-second grid admits only fresh pairs. The current strategy uses fixed log-price coefficients 0.055 and 0.065, up to 600 observations, a 30-observation minimum, entry at absolute Z of 2.2 and stop at 4. The screen requires an estimated half-life of 30 to 14,400 seconds. A starts at 500 USDT and B at 500 times the coefficient. The model estimates a move back to absolute Z of 0.4, deducts both entry and exit fees and estimates round-trip spread costs from available depth. It requires 15 bp net on combined gross exposure. These coefficients do not establish cointegration or dollar neutrality.
* The shadow record follows the first priced statistical signal per pair even if its modeled net return fails the threshold. One position per venue and pair can be open at a time. Exit on the first fresh observation reaching or crossing the signed 0.4 target or the adverse 4.0 stop with sufficient opposite depth. Entry and exit both use recorded VWAP and fixed quantities. Gross results already include crossing spreads. Positions still open at the cutoff are listed separately. These are hypothetical paths assuming immediate fills and available inventory, with no claim of realized P&L.
