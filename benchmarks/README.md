# Binance–OKX cross-exchange benchmark

On this cloud host the fixed-point C++ scanner ran **130.8× faster** than the matched Python scanner. Both produced the same decision code at every event under two fee schedules. Neither identified a trade meeting the 15 bp net requirement.

| Single-threaded measurement | Python 3.12.14 | C++17, GCC 14.2, -O3 |
|---|---:|---:|
| Median time per 31,269 updates | 38.171 ms | 0.292 ms |
| Updates per second in memory | 819,174 | 107,141,352 |
| Median time per 128 updates | 135.682 µs | 1.432 µs |
| P95 per 128 updates | 230.564 µs | 2.975 µs |
| P99 per 128 updates | 351.294 µs | 4.046 µs |

## Reproduce

From the repository root or unzipped bundle, run the following commands on Linux with Python 3.11+ and g++ installed. Replace four with the path to the original experiment directory if needed.

```bash
python benchmarks/test_cross.py
python benchmarks/run.py four
```

The runner compiles a temporary shared library. Inputs are books.gz, filters.json, results.json and low-fees.json from the 15-minute experiment. The benchmark targets this recording and its instrument constraints. No network or trading account is needed.

## Scope and checks

The loader reads 44,594 messages from the first 900 seconds, selects 31,269 BTC, ETH and SOL spot snapshots against USDT, and prepares both in-memory formats before timing. Python uses tuples and C++ uses contiguous fixed-size records. Both replace the appropriate snapshot reference, check freshness at 250 ms, check both directions, round the 1,000 USDT target to the shared lot step, walk displayed depth, subtract taker fees and write one classification byte per update. Valid books permit at most one positive direction. No other strategies are timed.

The runner compares all decision bytes at 10 and 1 bp per side and checks totals against the original engine reports. Of 25,095 fresh pairs, 18,964 positive spreads remained after depth and all were erased by baseline fees. The low-fee case gave 58 positive observations below the threshold. Synthetic tests cover all seven classifications, including qualifying decisions and stale quotes.

This run used an AMD EPYC 9V45 cloud host. After three warmup rounds, 21 rounds alternate implementation order with ten replays per timing. Each replay resets book state. results.json lists the per-replay mean for each round in nanoseconds. Throughput uses the median across rounds. A separate five passes time full 128-event blocks with nearest-rank percentiles. The last partial block is excluded from percentiles only.

This measures repeated in-memory computation, including a single Python-to-C++ call per full scan. File loading, JSON decoding, validation, packing, network delays, order submission and fills are excluded. Timing depends on machine load, memory layout and cache reuse. The ratio applies to these implementations only. The existing trading engine has not been switched to C++.

The recorded workload averaged about 35 selected updates per second. Python handled the compute portion of the entire window in about 38 ms. This leaves little evidence for a CPU bottleneck here. Profile data arrival, decoding and order handling under burst load before moving the live path to native code.
