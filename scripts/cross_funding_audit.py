"""Independent fill-to-fill repricing from recorded venue files."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.cross_funding_data import VENUES, assets


def audit(folder):
    trades = pd.read_csv(folder / "trades.csv", parse_dates=["entry", "exit"])
    ledger = []
    for a in assets():
        local = trades[trades.asset == a]
        for j, venue in enumerate(VENUES):

            def read(kind, exchange=venue, coin=a):
                df = pd.read_csv(folder / f"{coin}_{exchange}_{kind}.csv.gz")
                return df.set_index(pd.to_datetime(df.ms, unit="ms", utc=True).dt.floor("h"))

            perp, mark, r = map(read, ["perp", "mark", "funding"])
            cash = r.rate * r.settlement_mark.fillna(mark.open.reindex(r.index))
            for i, row in local.iterrows():
                side = np.sign(row.gap_bp) * (2 * j - 1)
                settlement = cash[(cash.index > row.entry) & (cash.index < row.exit)]
                if settlement.isna().any():
                    raise ValueError("Unpriced settlement")
                got = -side * row.qty * settlement.sum()
                prices = perp.open.loc[[row.entry, row.exit]]
                gain = side * row.qty * prices.diff().iloc[-1]
                cost = row.qty * prices.sum() * (6 + 0.5 * j) / 10000
                np.testing.assert_allclose(
                    [got, got + gain - cost],
                    [row[venue + "_funding"], row[venue + "_net"]],
                    atol=1e-7,
                )
                ledger.append(
                    {
                        "id": i,
                        "venue": venue,
                        "method": row.method,
                        "asset": a,
                        "events": len(settlement),
                        "funding": got,
                        "price_gain": gain,
                        "cost": cost,
                        "turnover": row.qty * prices.sum(),
                        "net": got + gain - cost,
                    }
                )
    result = pd.DataFrame(ledger)
    totals = result.groupby("id").sum(numeric_only=True)
    np.testing.assert_allclose(totals.net, trades.net, atol=1e-7)
    np.testing.assert_allclose(totals.net - 0.0002 * totals.turnover, trades.stress, atol=1e-7)
    for method, sub in trades.groupby("method"):
        for k, week in sub.groupby("week"):
            if len(week) > 6 or week.asset.duplicated().any():
                raise ValueError("Duplicate exposure")
            for venue in VENUES:
                available = 6000 + sub[sub.week < k][venue + "_net"].sum()
                if (week.qty * week["entry_" + venue]).sum() > 0.9 * available + 1e-6:
                    raise ValueError("Venue overallocated")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder
    df = audit(folder)
    df.to_csv(folder / "audit.csv", index=False)
    stats = df.groupby("method")[
        ["events", "funding", "turnover", "cost", "price_gain", "net"]
    ].sum()
    stats["breakeven_bp"] = 10000 * (stats.funding + stats.price_gain) / stats.turnover
    print(stats.to_string())
