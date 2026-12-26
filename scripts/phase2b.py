"""Phase 2B.1–2, offline only. See docs/phase2b_protocol.md."""

import argparse
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests

from scripts.universe_history import POOL, START
from src.strategies.pair_model import estimate, integration_test

N = 90 * 24
CASH = 5000
MODES = ("corrected", "exploratory")


def load(folder):
    ranking = pd.read_csv(folder / "liquidity.csv")
    if sorted(ranking.asset) != sorted(POOL) or not ranking.median_daily_usdt.gt(0).all():
        raise ValueError("Invalid candidate pool")
    assets = ranking.nlargest(30, "median_daily_usdt").asset
    times = pd.date_range(START, periods=4 * N, freq="h")
    opens, logs = {}, {}
    for name in sorted(assets):
        df = pd.read_csv(folder / f"{name}.csv.gz", nrows=4 * N)
        if not pd.DatetimeIndex(pd.to_datetime(df.ms, unit="ms", utc=True)).equals(times):
            raise ValueError(f"Misaligned hourly bars for {name}")
        if not np.isfinite(df.values).all() or (df.values <= 0).any():
            raise ValueError(f"Bad data for {name}")
        opens[name] = df.open.to_numpy()
        logs[name] = np.log(df.close.to_numpy())
    return times, pd.DataFrame(opens, index=times), pd.DataFrame(logs, index=times)


def slope(a, b):
    x = b - b.mean()
    return float(x @ (a - a.mean()) / (x @ x)) if x @ x > 0 else np.nan


def half_life(residual):
    phi = slope(residual[1:], residual[:-1])
    return -np.log(2) / np.log(phi) if 0 < phi < 1 else np.inf


def choose(table, column):
    selected = []
    used = set()
    for row in table[table[column]].sort_values(["p", "a", "b"]).itertuples():
        if row.a in used or row.b in used:
            continue
        selected.append(row.Index)
        used.update((row.a, row.b))
        if len(selected) == 5:
            break
    return table.index.isin(selected)


def screen(train):
    series = {sym: train[sym].to_numpy() for sym in sorted(train)}
    tests = {name: integration_test(x) for name, x in series.items()}
    records = []
    for a, b in combinations(series, 2):
        x, y = series[a], series[b]
        model, p = estimate(x, y)
        if not np.isfinite(p):
            raise ValueError(f"Undefined pair test {a}-{b}")
        mid = len(x) // 2
        records.append(
            {
                "a": a,
                "b": b,
                "beta": model.beta,
                "center": model.center,
                "sigma": model.sigma,
                "p": p,
                "half_life": half_life(x - model.beta * y),
                "first_beta": slope(x[:mid], y[:mid]),
                "second_beta": slope(x[mid:], y[mid:]),
                "a_level": tests[a][0],
                "a_diff": tests[a][1],
                "b_level": tests[b][0],
                "b_diff": tests[b][1],
            }
        )
    f = pd.DataFrame(records)
    f["q"] = multipletests(f.p, method="fdr_by")[1]
    f["bonferroni"] = f.p < 0.05 / (3 * len(f))
    f["i1"] = (f.a_level > 0.05) & (f.b_level > 0.05) & (f.a_diff < 0.05) & (f.b_diff < 0.05)
    f["structure"] = (
        f.i1 & (f.beta > 0) & (f.first_beta > 0) & (f.second_beta > 0) & f.half_life.between(2, 72)
    )
    for mode, passed in zip(MODES, (f.q <= 0.05, f.p < 0.05), strict=True):
        f[mode + "_eligible"] = passed & f.structure
        f[mode] = choose(f, mode + "_eligible")
    return f


def fit_blocks(logs):
    tables = []
    for block in range(1, 4):
        history = logs.iloc[(block - 1) * N : block * N]
        table = screen(history)
        table["block"] = block
        table["last_training_bar"] = history.index[-1]
        tables.append(table)
    return pd.concat(tables, ignore_index=True)


def simulate(z, opens, beta):
    """Mark positions at hourly opens and charge turnover at each fill."""
    out = []
    delta = np.zeros(len(z))
    position = None
    armed = True
    for i in range(1, len(z) - 1):
        fill = i + 1
        final = fill == len(z) - 1
        if position is None:
            if abs(z[i]) <= 0.4:
                armed = True
            if armed and not final and abs(z[i - 1]) < 2.2 <= abs(z[i]) < 4:
                sign = np.sign(z[i])
                qty = -sign * 1000 * np.array([1, -beta]) / (1 + beta) / opens[fill]
                position = fill, qty, sign
            continue
        start, qty, sign = position
        signed = sign * z[i]
        if signed <= 0.4:
            reason = "target"
        elif signed >= 4:
            reason = "stop"
        elif fill - start >= 168:
            reason = "timeout"
        elif final:
            reason = "block_end"
        else:
            continue
        gross = float((opens[fill] - opens[start]) @ qty)
        costs = opens[[start, fill]] @ abs(qty)
        turnover = float(sum(costs))
        delta[start + 1 : fill + 1] += np.diff(opens[start : fill + 1], axis=0) @ qty
        delta[[start, fill]] -= costs * 0.001
        out.append(
            {
                "start": start,
                "end": fill,
                "hours": fill - start,
                "reason": reason,
                "entry_z": z[start - 1],
                "exit_z": z[i],
                "gross": gross,
                "turnover": turnover,
                "net_10bp": gross - 0.001 * turnover,
                "net_1bp": gross - 0.0001 * turnover,
                "net_12bp": gross - 0.0012 * turnover,
            }
        )
        armed = abs(z[i]) <= 0.4
        position = None
    return out, delta


def metrics(rows, delta):
    pnl = np.array([row["net_10bp"] for row in rows])
    if not np.isclose(pnl.sum(), delta.sum(), atol=1e-7):
        raise ValueError("Trade and hourly accounting disagree")
    equity = np.r_[CASH, CASH + delta.cumsum()]
    days = equity[::24]
    ret = np.diff(days) / days[:-1]
    losses = -pnl[pnl < 0].sum()
    return {
        "trades": len(rows),
        "wins": int(sum(pnl > 0)),
        **{col: sum(r[col] for r in rows) for col in ("gross", "net_10bp", "net_1bp", "net_12bp")},
        "profit_factor": pnl[pnl > 0].sum() / losses if losses else None,
        "sharpe": ret.mean() / ret.std(ddof=1) * np.sqrt(365) if ret.std() > 0 else None,
        "drawdown_pct": 100 * max(1 - equity / np.maximum.accumulate(equity)),
    }


def evaluate(times, opens, logs, screened):
    summaries = []
    trades = []
    equity = pd.DataFrame(index=times[N:])
    for mode in MODES:
        portfolio = []
        changes = []
        for k in range(1, 4):
            selected = screened[(screened.block == k) & screened[mode]]
            period = slice(k * N, (k + 1) * N)
            dates = times[period]
            delta = np.zeros(N)
            rows = []
            for row in selected.itertuples():
                a, b = row.a, row.b
                prices = opens.iloc[period][[a, b]].to_numpy()
                x, y = logs.iloc[period][[a, b]].to_numpy().T
                z = (x - row.beta * y - row.center) / row.sigma
                pair_trades, marks = simulate(z, prices, row.beta)
                delta += marks
                for r in pair_trades:
                    rows.append(
                        {
                            "mode": mode,
                            "block": k,
                            "pair": a + "-" + b,
                            "beta": row.beta,
                            "entry": dates[r.pop("start")],
                            "exit": dates[r.pop("end")],
                            **r,
                        }
                    )
            summaries.append(
                {"mode": mode, "block": str(k), "pairs": len(selected), **metrics(rows, delta)}
            )
            changes.append(delta)
            portfolio.extend(rows)
        trades.extend(portfolio)
        changes = np.concatenate(changes)
        summaries.append(
            {
                "mode": mode,
                "block": "all",
                "pairs": int(screened[mode].sum()),
                **metrics(portfolio, changes),
            }
        )
        equity[mode] = CASH + changes.cumsum()
    return pd.DataFrame(summaries), pd.DataFrame(trades), equity


def diagnostics(folder, logs, table, trades, equity):
    """After scoring only. None of these results feed into the selectors."""
    checks = []
    for r in table[table.exploratory].itertuples():
        test = logs.iloc[r.block * N : (r.block + 1) * N]
        fit, p = estimate(test[r.a].to_numpy(), test[r.b].to_numpy())
        pair = r.a + "-" + r.b
        rows = (
            trades[
                (trades["mode"] == "exploratory")
                & (trades.pair == pair)
                & (trades.block == r.block)
            ]
            if len(trades)
            else trades
        )
        checks.append(
            {
                "block": r.block,
                "pair": pair,
                "train_p": r.p,
                "next_p": p,
                "beta": r.beta,
                "next_beta": fit.beta,
                "trades": len(rows),
                "net_10bp": rows.net_10bp.sum() if len(rows) else 0.0,
            }
        )
    pd.DataFrame(checks).to_csv(folder / "persistence.csv", index=False)
    # Circular block resampling of realized daily changes, conditional on this universe.
    days = np.diff(np.r_[CASH, equity.exploratory.to_numpy()[23::24]])
    rng = np.random.default_rng(412)
    stats = []
    for width in (7, 14, 28):
        starts = rng.integers(len(days), size=(10000, (len(days) + width - 1) // width))
        indices = (starts[:, :, None] + np.arange(width)) % len(days)
        totals = days[indices.reshape(len(starts), -1)[:, : len(days)]].sum(axis=1)
        lo, hi = np.quantile(totals, [0.025, 0.975])
        stats.append({"block_days": width, "p025_usdt": lo, "p975_usdt": hi})
    pd.DataFrame(stats).to_csv(folder / "resampling.csv", index=False)


def run(folder):
    times, opens, logs = load(folder)
    table = fit_blocks(logs)
    summary, trades, equity = evaluate(times, opens, logs, table)
    table.to_csv(folder / "screen.csv", index=False)
    summary.to_csv(folder / "summary.csv", index=False)
    trades.to_csv(folder / "trades.csv", index=False)
    equity.to_csv(folder / "equity.csv", index_label="utc")
    diagnostics(folder, logs, table, trades, equity)
    print(summary.round(3).to_string(index=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    run(cli.parse_args().folder)
