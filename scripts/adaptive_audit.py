"""Reprice the exported ledger independently and plot daily marked P&L."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.adaptive_study import load
from scripts.phase2b import CASH


def verify(folder):
    opens, _ = load(folder)
    trades = pd.read_csv(folder / "trades.csv", parse_dates=["entry", "exit"])
    filters = pd.read_csv(folder / "filters.csv")
    screens = pd.read_csv(folder / "screens.csv")
    summary = pd.read_csv(folder / "summary.csv")
    equity = pd.read_csv(folder / "equity.csv", index_col="utc", parse_dates=True)
    if not equity.index.equals(opens.index[-len(equity) :]):
        raise ValueError("Clock mismatch")
    if not (
        filters.crossings
        == filters.beta_rejected + filters.ou_rejected + filters.regime_rejected + filters.trades
    ).all():
        raise ValueError("Unreconciled entries")
    for row in summary[summary.period == "all"].itertuples():
        ledger = trades[(trades["mode"] == row.mode) & (trades.method == row.method)]
        if len(ledger) != row.trades:
            raise ValueError("Count mismatch")
        marks = pd.Series(0.0, index=equity.index)
        used = {}
        for trade in ledger.sort_values("entry").itertuples():
            a, b = trade.pair.split("-")
            chosen = screens[(screens.fold == trade.fold) & (screens.a == a) & (screens.b == b)]
            if len(chosen) != 1 or not chosen.iloc[0][row.mode]:
                raise ValueError("Trade outside selection")
            if any(s in used and used[s] >= trade.entry for s in (a, b)):
                raise ValueError("Overlapping exposure")
            used[a] = used[b] = trade.exit
            if not 0 < trade.hours <= 168 or trade.exit - trade.entry != pd.Timedelta(
                hours=trade.hours
            ):
                raise ValueError("Invalid holding period")
            prices = opens.loc[trade.entry : trade.exit, [a, b]]
            relative = prices / prices.iloc[0]
            if not np.isfinite(relative.values).all():
                raise ValueError("Missing price")
            dollar_a = -np.sign(trade.entry_z) * 1000 / (1 + trade.beta)
            path = dollar_a * ((relative[a] - 1) - trade.beta * (relative[b] - 1))
            exit_value = abs(dollar_a) * (relative[a].iloc[-1] + trade.beta * relative[b].iloc[-1])
            for bp in (1, 10, 12):
                expected = path.iloc[-1] - (1000 + exit_value) * bp / 10000
                np.testing.assert_allclose(expected, getattr(trade, f"net_{bp}bp"), atol=1e-8)
            marks.loc[prices.index] += path.diff().fillna(0)
            marks.loc[trade.entry] -= 1
            marks.loc[trade.exit] -= exit_value / 1000
        np.testing.assert_allclose(
            CASH + marks.cumsum(), equity[row.mode + "_" + row.method], atol=1e-7, rtol=0
        )
    return equity


def plot(equity, path):
    series = equity.iloc[23::24] - CASH
    line = series.exploratory_full.to_numpy()
    x = lambda i: 80 + 820 * i / len(line)
    y = lambda value: 268 - value * 0.95
    boundary = x(180)
    chart = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="460" viewBox="0 0 960 460" font-family="sans-serif" fill="#142b42">',
        '<rect width="960" height="460" fill="#ffffff"/>',
        '<text x="34" y="36" font-size="22" font-weight="bold">Exploratory portfolio · cumulative net P&amp;L in USDT</text>',
        '<text x="34" y="62" font-size="15">Daily marks at 10 bp per fill · 5,000 USDT starting capital · 2026 UTC</text>',
        f'<rect x="{boundary}" y="82" width="{900 - boundary}" height="305" fill="#fdf1e7"/>',
    ]
    if line.min() < -120 or line.max() > 190:
        raise ValueError("Chart range needs updating")
    for value in (-100, -50, 0, 50, 100, 150):
        color = "#68788a" if value == 0 else "#d5dfe8"
        chart.append(
            f'<path d="M80 {y(value)}H900" stroke="{color}"/><text x="65" y="{y(value) + 5}" text-anchor="end" font-size="14">{value}</text>'
        )
    points = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(np.r_[0, line]))
    chart.append(f'<polyline fill="none" stroke="#076e77" stroke-width="2.5" points="{points}"/>')
    for i, label in [
        (0, "Apr 1"),
        (60, "May 31"),
        (120, "Jul 30"),
        (180, "Sep 28"),
        (269, "Dec 25"),
    ]:
        chart.append(f'<text x="{x(i)}" y="413" text-anchor="middle" font-size="14">{label}</text>')
    chart.extend(
        [
            f'<text x="{boundary + 14}" y="104" font-size="15" font-weight="bold">Final 89 days</text>',
            f'<text x="{boundary + 14}" y="126" font-size="15">Change {line[-1] - line[179]:+.2f} USDT</text>',
            '<text x="80" y="446" font-size="14">Full adaptive model, relaxed pair screen. Strict model had no trades during validation.</text></svg>',
        ]
    )
    path.write_text("\n".join(chart))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder
    equity = verify(folder)
    print("Verified all eight portfolios", len(equity), "hourly marks each")
    plot(equity, folder / "equity.svg")
