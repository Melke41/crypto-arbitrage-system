"""Run the predeclared funding study against stored exchange data."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.carry_history import END, ROUTES, START, H
from src.strategies.carry_replay import RULES, WEEK, forecasts, replay

BLOCK = 180 * 24
CAPITAL = 12000
PERP_BP = {"binance": 5.0, "bybit": 5.5}


def load(folder, venue, symbol):
    def read(kind):
        return pd.read_csv(folder / f"{venue}_{symbol}_{kind}.csv.gz")

    idx = np.arange(START, END, H)
    df = pd.DataFrame(index=pd.to_datetime(idx, unit="ms", utc=True))
    for name in ("spot", "perp", "mark"):
        frame = read(name)
        if (
            not np.array_equal(frame.ms, idx)
            or not np.isfinite(frame.values).all()
            or (frame.values <= 0).any()
        ):
            raise ValueError(f"Bad {name} series")
        if (frame.high < frame.open).any() or (frame.low > frame.open).any():
            raise ValueError("Invalid range")
        df[name] = frame.open.values
        if name == "mark":
            df["high"] = frame.high.values
    funding = read("funding")
    if (
        not np.array_equal(funding.ms // H, idx[::8] // H)
        or not np.isfinite(funding.rate).all()
        or (funding.ms % H > 60000).any()
    ):
        raise ValueError("Missing or unscheduled settlement")
    df["rate"] = np.nan
    df.iloc[::8, df.columns.get_loc("rate")] = funding.rate.to_numpy()
    marks = funding.settlement_mark.fillna(pd.Series(df.mark.values[::8]))
    if not np.isfinite(marks).all() or (marks <= 0).any():
        raise ValueError("Invalid funding mark")
    df["payment"] = 0.0
    df.iloc[::8, df.columns.get_loc("payment")] = (marks * funding.rate).values
    return df


def diagnostics(df, signals, tag):
    future = signals.week.shift(-WEEK)
    records = []
    for j in range(4):
        lo, hi = j * BLOCK, (j + 1) * BLOCK
        sub = df.iloc[lo:hi]
        rates = sub.rate.dropna().to_numpy() * 10000
        positive = rates[:-1] > 0
        available = signals.iloc[lo : hi - WEEK].dropna()
        predicted = available.week
        actual = future.loc[predicted.index]
        hurdle = 2 * (11 + PERP_BP[tag["venue"]] + 1) + 15
        qualified = (predicted >= hurdle) & (available.rate > 0)
        records.append(
            {
                **tag,
                "block": j + 1,
                "settlements": len(rates),
                "mean_bp": rates.mean(),
                "sum_bp": rates.sum(),
                "positive_pct": 100 * (rates > 0).mean(),
                "positive_next_pct": 100 * (rates[1:][positive] > 0).mean(),
                "nonpositive_next_pct": 100 * (rates[1:][positive] <= 0).mean(),
                "weekly_forecasts": len(predicted),
                "mae_bp": abs(actual - predicted).mean(),
                "zero_mae_bp": abs(actual).mean(),
                "week_corr": actual.corr(predicted),
                "above_hurdle": int(qualified.sum()),
                "three_bp": int((rates >= 3).sum()),
                "median_basis_bp": ((sub.perp / sub.spot - 1) * 10000).median(),
            }
        )
    return records


def summarize(rows, pnl):
    net = np.array([r["net"] for r in rows])
    if not np.isclose(net.sum(), pnl.sum(), atol=1e-7):
        raise ValueError("Portfolio reconciliation failed")
    equity = np.r_[CAPITAL, CAPITAL + pnl.cumsum()]
    day = equity[::24]
    returns = np.diff(day) / day[:-1]
    losses = -net[net < 0].sum()
    return {
        "trades": len(rows),
        "wins": int(sum(net > 0)),
        **{
            k: sum(r[k] for r in rows)
            for k in (
                "settlements",
                "funding",
                "basis_gain",
                "cost",
                "net",
                "maker_net",
                "stress_net",
            )
        },
        "return_pct": net.sum() / CAPITAL * 100,
        "drawdown_pct": 100 * max(1 - equity / np.maximum.accumulate(equity)),
        "sharpe": returns.mean() / returns.std(ddof=1) * np.sqrt(365) if returns.std() else None,
        "profit_factor": net[net > 0].sum() / losses if losses else None,
        "hours_pct": sum(r["hours"] for r in rows) * 100 / (len(ROUTES) * len(pnl)),
        "margin_exits": sum(r["reason"] == "margin" for r in rows),
        "breaches": sum(r["min_distance"] <= 0 for r in rows),
        "breaches_2x": sum(r["min_distance_2x"] <= 0 for r in rows),
    }


def study(folder):
    records = []
    stats = []
    deltas = {rule: np.zeros((END - START) // H) for rule in RULES}
    for venue, symbol in ROUTES:
        tag = {"venue": venue, "symbol": symbol}
        df = load(folder, venue, symbol)
        sig = forecasts(df)
        stats.extend(diagnostics(df, sig, tag))
        for rule in RULES:
            for j in range(4):
                sl = slice(j * BLOCK, (j + 1) * BLOCK)
                trades, marks = replay(df.iloc[sl], sig.iloc[sl], rule, PERP_BP[venue])
                deltas[rule][sl] += marks
                records.extend({**tag, "rule": rule, "block": j + 1, **r} for r in trades)
    summary = []
    for rule, pnl in deltas.items():
        for label, first, last in [
            ("initial", 0, 2),
            ("comparison", 2, 3),
            ("validation", 3, 4),
            ("all", 0, 4),
        ]:
            rows = [r for r in records if r["rule"] == rule and first < r["block"] <= last]
            summary.append(
                {
                    "rule": rule,
                    "period": label,
                    **summarize(rows, pnl[first * BLOCK : last * BLOCK]),
                }
            )
    equity = pd.DataFrame(
        {rule: CAPITAL + pnl.cumsum() for rule, pnl in deltas.items()}, index=df.index
    )
    return {
        "summary": pd.DataFrame(summary),
        "trades": pd.DataFrame(records),
        "rates": pd.DataFrame(stats),
        "equity": equity.rename_axis("utc").reset_index(),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder
    result = study(folder)
    for k, v in result.items():
        v.to_csv(folder / (k + ".csv"), index=False)
    print(result["summary"].round(3).to_string(index=False))
