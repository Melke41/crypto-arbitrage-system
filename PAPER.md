# BTC/USDT public feed and paper execution

From the extracted folder on Ubuntu, use Python 3.12 and three terminals. No API key, .env file or exchange account is required. Do not copy credentials into this project for this check.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
EXECUTION_MODE=PAPER .venv/bin/python -m src.main
```

In a second terminal in this folder run `.venv/bin/python scripts/burn_in_monitor.py --watch --interval 3`. Optional third terminal for `.venv/bin/streamlit run dashboard/app.py`. Open http://127.0.0.1:8000/health for the underlying values. Stop with Ctrl+C.

1. Confirm PAPER. The CLI only runs paper execution and binds to loopback. The public feeds use production market data regardless of testnet settings. Earlier deployment and live trading instructions do not apply.
2. Watch updates increase on both venues over successive polls. Inspect bid, ask, age_ms, fresh and errors. Freshness is measured since local receipt. A quiet book can exceed 250 ms without disconnecting. DEGRADED indicates one or more feeds lack a fresh book.
3. Binance sends ten-level snapshots. Kraken v2 sends a snapshot then incremental changes verified by CRC32. A disconnect or bad checksum clears the cached cross-exchange quote and triggers a retry. The feed covers one spot pair only. No funding, triangle or pairs data is supplied.
4. Check tests with `.venv/bin/python -m pytest tests/unit tests/simulation -q`. Historical replay still uses wall time for freshness. Do not use this version to infer historical P&L. Previous 500-record fix included.

## Exchange study
Run `.venv/bin/python venues.py` in a new directory containing the script with its dependencies available (or use the absolute path to the venv interpreter). Requires curl. See venue-results.txt. January 1 2025 UTC, Tardis public first-day snapshots, latest receipt at each 100 ms grid point, both ages at most 250 ms, top five levels walked for 0.1 BTC. Two-sided depth is the fraction of fresh samples on that venue with enough displayed quantity on each side. Priceable means at least one direction has sufficient depth on both venues. Maximum is the best direction before fees. Counts are repeated observations, not independent trades. Local timestamps, limited depth, one holiday and unmodeled latency limit interpretation.

Indicative spot fees per side, in basis points. Model Binance 10 and Kraken 40. OKX regular maker/taker 8/10 (https://www.okx.com/fees), Bybit VIP 0 10/10 (https://www.bybit.com/en/help-center/article/Trading-Fee-Structure). Verify local eligibility, pair and account pricing before modeling changes. No third exchange connected.

## Phase 1 acceptance check

From the project root after installation run the standalone diagnostic. It starts its own paper engine using model defaults. No separate server or exchange credentials are needed.

```bash
.venv/bin/python -m scripts.feed_check --seconds 90 > session.json
```

The report prints at the end. Exit code 0 means both feeds delivered updates and at least one fresh pair reached the strategy. It does not certify uninterrupted availability. Increase the duration to 10800 for a three-hour observation. Keep the terminal open. Save each report under a different filename.

- Check that each venue's updates grow, and inspect errors, latest quote age and dropped telemetry. Fresh samples are once-per-second checks, including startup.
- Each incoming update either waits for the peer, fails freshness or metadata validation, or produces a fresh pair. A fresh pair triggers two directional comparisons. The same price gap can be observed repeatedly.
- Each direction has one outcome. No positive quote means the selling bid does not beat the buying ask. Size or depth covers incompatible quantity limits and thin books. Depth can erase the top quote advantage. Fees can erase a remaining advantage. Below threshold means a positive net return fell short of the configured requirement. Qualified means the quote passed pricing, before final evaluation and risk checks.
- Risk rejections and execution statuses are downstream counters. Missing counters mean zero occurrences. Compare the checks with the totals before drawing conclusions. An error mid-update can interrupt accounting.
- A run with no qualifying quotes cannot measure profitability. The default check uses a target of 1,000 USDT, a 250 ms local age limit, model taker fees of 10 and 40 basis points, and a 15 bp minimum net edge.
- A simulated disconnect test verifies that the old book is dropped before a new snapshot is accepted. Complete a full-session stability run before treating a short check as representative.
