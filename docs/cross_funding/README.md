# Phase 3B | Can a weekly funding gap pay for both legs?

**Keep this strategy in simulation.** The weekly screen found one qualifying trade in 1,421 decisions. Forcing six trades each week earned 115.22 USDT in funding and spent 591.94 USDT on execution. Even perfect Binance maker fills at the modeled fee would leave a loss of 289.03 USDT.

## Historical results

We screened 30 assets from January 1 through December 16, 2026 UTC. Only 29 had enough paired history at a weekly decision. Bybit FET arrived too late. After one warm-up week we ran 49 weekly portfolios, reserving the final 14 for validation. The [protocol](protocol.md) fixes the rules and documents gaps in reported settlements. Each simulation starts with 6,000 USDT per venue. Amounts below are USDT, rounded independently.

| Weekly rule | Trades | Wins | Funding | Price P&L | Costs | Net | Validation net | Higher friction net | Binance maker net |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Require 40 bp | 1 | 0 | −0.95 | −0.28 | 2.20 | −3.43 | No trades | −4.14 | −2.72 |
| Six largest gaps | 294 | 13 | 115.22 | −1.74 | 591.94 | −478.47 | −111.62 | −667.89 | −289.03 |
| Six sized by gap | 294 | 13 | 48.32 | −2.69 | 207.00 | −161.37 | −37.55 | −227.61 | −95.13 |

- INJ qualified on February 26 with a trailing 141.26 bp difference. Over the next week the Binance short paid 2.17 and the Bybit long received 1.22 across 57 settlements. The rate advantage reversed. One observation cannot establish expected returns.
- Among the six largest gaps each week, 228 trades earned positive funding. Only 13 finished profitable. The break-even cost averaged 1.20 bp per fill across 947,109 USDT of turnover, versus roughly 6.25 bp modeled. Both six-asset rules lost money every week. Scaling reduced exposure.
- The equal allocation returned −3.99% with 4.00% maximum drawdown. Binance gained 1,016.25 while Bybit lost 1,494.72. The wallets cannot share collateral. Both six-asset rules triggered 18 early exits each. No modeled maintenance breach occurred at 1x or in the conditional 2x check. Hourly marks, fixed maintenance and next-open exits cannot reproduce an exchange liquidation engine.

## Five-minute public feed pilot

On December 26, 2026 around 18:51 UTC, we simulated 30 passive entries on each of six assets at 900 USDT per leg. Of 180 attempts, 132 expired, 34 lacked fresh entry quotes, one would cross immediately and three filled partially. Ten modeled full fills left five with insufficient hedge depth and one with a stale hedge quote. **Four of 180 attempts (2.2%) passed both legs.** Two were FET and two SUI. For the three with fresh hedge references, adverse movement over 250 ms was 0, 0 and 1.75 bp.

Only FET cleared the screen at capture time. Its trailing gap of −47.89 bp favored buying Binance and shorting Bybit. Both simulated paired entries started at unfavorable price differences of 7.51 and 2.50 bp. This short replay measures entry feasibility only. No orders were placed. Repeated attempts are dependent, queue priority is approximate and partial fills could leave unhedged exposure. No exit or funding receipt was observed for these attempts.

## Reproduction

From the extracted research bundle, run the following commands in a clean Python environment.

```bash
python -m pip install -r requirements-phase3b.txt
python -m scripts.cross_funding_study phase3b
python -m scripts.cross_funding_audit phase3b
python -m scripts.cross_funding_pilot phase3b
python -m pytest -q tests/unit/test_cross_funding.py
```

The repository includes [summary](summary.csv), [signals](signals.csv), [trades](trades.csv), [independent settlement accounting](audit.csv), [pilot ranking](live_rank.csv) and [entry attempts](attempts.csv). Raw inputs are in the bundle. To collect new public data use `python -m scripts.cross_funding_data history` and `python -m scripts.cross_funding_live fresh` in separate new directories. A fresh feed will differ.

The next experiment should measure how much turnover falls when existing pairs stay open while their expected funding still covers incremental costs. Freeze that rule before collecting a fresh validation period. Multiweek forward profitability remains untested.
