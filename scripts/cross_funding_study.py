"""Fixed weekly walk-forward study, one account per exchange."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.cross_funding_data import HOURS, START, VENUES, H, assets
from src.strategies.cross_funding import METHODS, WEEK, position, select


def market(folder, asset):
    grid = START + np.arange(HOURS) * H
    prices = []
    lows = []
    highs = []
    rates = []
    fund = []
    for venue in VENUES:

        def read(kind, exchange=venue):
            return pd.read_csv(folder / f"{asset}_{exchange}_{kind}.csv.gz")

        perp = read("perp").set_index("ms").reindex(grid)
        mark = read("mark").set_index("ms").reindex(grid)
        r = read("funding")
        r = r[r.ms >= mark.open.first_valid_index()].reset_index(drop=True)
        at = (r.ms - START) // H
        if (
            at.duplicated().any()
            or (r.ms % H > 60000).any()
            or at.diff().max() > 8
            or not np.isfinite(r.rate).all()
        ):
            raise ValueError(f"Bad settlements for {asset} {venue}")
        effective = r.settlement_mark.fillna(pd.Series(mark.open.to_numpy()[at]))
        if not np.isfinite(effective).all() or (effective <= 0).any():
            raise ValueError("Missing funding price")
        rate = np.zeros(HOURS)
        money = np.zeros(HOURS)
        rate[at] = r.rate
        money[at] = effective * r.rate
        rate[: int(at.min())] = np.nan
        rate[int(at.max()) + 8 :] = np.nan
        rates.append(rate)
        fund.append(money)
        prices.append(perp.open.values)
        lows.append(mark.low.values)
        highs.append(mark.high.values)
    return {
        "price": np.column_stack(prices),
        "adverse": np.stack([np.column_stack(lows), np.column_stack(highs)], axis=2),
        "rate": np.column_stack(rates),
        "funding": np.column_stack(fund),
    }


def rank(data, t):
    gaps = {}
    for asset, d in data.items():
        rate = d["rate"][t - WEEK : t]
        if (
            len(rate) == WEEK
            and np.isfinite(rate).all()
            and np.isfinite(d["price"][t - WEEK : t]).all()
        ):
            gap = (rate[:, 0] - rate[:, 1]).sum() * 10000
            gaps[asset] = float(gap)
    return gaps


def metrics(rows, marks):
    net = np.array([r["net"] for r in rows])
    equity = np.r_[12000, 12000 + marks.sum(axis=1).cumsum()]
    np.testing.assert_allclose(net.sum(), equity[-1] - 12000, atol=1e-7)
    daily = equity[::24]
    returns = np.diff(daily) / daily[:-1]
    losses = -net[net < 0].sum()
    return {
        "trades": len(rows),
        "wins": int((net > 0).sum()),
        **{
            key: sum(r[key] for r in rows)
            for key in [
                "funding",
                "basis",
                "cost",
                "net",
                "stress",
                "maker",
                "binance_net",
                "bybit_net",
            ]
        },
        "return_pct": net.sum() / 120,
        "drawdown_pct": max(1 - equity / np.maximum.accumulate(equity)) * 100,
        "sharpe": returns.mean() / returns.std(ddof=1) * np.sqrt(365)
        if returns.std() > 0
        else None,
        "profit_factor": net[net > 0].sum() / losses if losses else None,
        "guards": sum(r["reason"] == "guard" for r in rows),
        "breach_1x": sum(r["distance_1x"] <= 0 for r in rows),
        "breach_2x": sum(r["distance_2x"] <= 0 for r in rows),
    }


def run(folder):
    idx = pd.to_datetime(START + np.arange(HOURS) * H, unit="ms", utc=True)
    data = {a: market(folder, a) for a in assets()}
    ledger = []
    summary = []
    opportunities = []
    equity = pd.DataFrame(index=idx)
    for method in METHODS:
        wallet = np.array([6000.0, 6000.0])
        weekly = []
        actual = np.zeros((HOURS, 2))
        for week in range(1, 50):
            t = week * WEEK + 1
            end = min(t + WEEK, HOURS - 1)
            gaps = rank(data, t)
            if method == "strict":
                for asset, gap in gaps.items():
                    future = data[asset]["rate"][t:end]
                    opportunities.append(
                        {
                            "week": week,
                            "start": idx[t],
                            "asset": asset,
                            "gap_bp": gap,
                            "next_signed_bp": np.sign(gap)
                            * 10000
                            * (future[:, 0] - future[:, 1]).sum(),
                        }
                    )
            cap = 0.15 * min(6000.0, *wallet)
            if cap <= 0:
                raise ValueError("Venue depleted")
            delta = np.zeros((WEEK, 2))
            for asset, gap, weight in select(gaps, method):
                block = {key: x[t : end + 1] for key, x in data[asset].items()}
                trade, changes = position(block, gap, cap * weight)
                ledger.append(
                    {
                        "method": method,
                        "week": week,
                        "asset": asset,
                        "gap_bp": gap,
                        "limit": cap * weight,
                        "entry": idx[t],
                        "exit": idx[t + trade["hours"]],
                        **trade,
                    }
                )
                actual[t : end + 1] += changes
                delta[: len(changes) - 1] += changes[:-1]
                if len(changes) <= WEEK:
                    delta[len(changes) - 1] += changes[-1]
                else:
                    delta[-1] += changes[-1]
            wallet += delta.sum(axis=0)
            weekly.append(delta)
        for period, lo, hi in [("initial", 0, 35), ("validation", 35, 49), ("all", 0, 49)]:
            subs = [r for r in ledger if r["method"] == method and lo < r["week"] <= hi]
            summary.append(
                {"method": method, "period": period, **metrics(subs, np.concatenate(weekly[lo:hi]))}
            )
        portfolio = actual.cumsum(axis=0) + 6000
        np.testing.assert_allclose(portfolio[-1], wallet)
        for j, venue in enumerate(VENUES):
            equity[method + "_" + venue] = portfolio[:, j]
    for key, rows in [("trades", ledger), ("summary", summary), ("signals", opportunities)]:
        pd.DataFrame(rows).to_csv(folder / (key + ".csv"), index=False)
    equity.to_csv(folder / "equity.csv", index_label="utc")
    print(pd.DataFrame(summary).round(2).to_string(index=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    run(cli.parse_args().folder)
