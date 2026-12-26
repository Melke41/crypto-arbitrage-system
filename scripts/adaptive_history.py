"""Collect the reserved 2026 market sample without using BTC, ETH or SOL."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from scripts.universe_history import HOUR, POOL, bars

START = pd.Timestamp("2026-01-01", tz="UTC")
CANDIDATES = sorted(set(POOL) - {"BTC", "ETH", "SOL"})
COUNT = 359 * 24


def available(asset):
    # Last contiguous TONUSDT bar observed on this market was June 30 at 02 UTC.
    return 180 * 24 + 3 if asset == "TON" else COUNT


def rank(asset):
    rows = bars(asset, START - pd.Timedelta(days=31), 31, 24 * HOUR)
    return asset, float(pd.Series([float(r[7]) for r in rows]).median())


def collect(folder):
    folder.mkdir(exist_ok=True)

    def fetch(asset):
        path = folder / (asset + ".csv.gz")
        if not path.exists():
            data = [(r[0], r[1], r[4]) for r in bars(asset, START, available(asset), HOUR)]
            pd.DataFrame(data, columns=["ms", "open", "close"]).to_csv(path, index=False)
        print(asset, flush=True)

    with ThreadPoolExecutor(5) as workers:
        path = folder / "liquidity.csv"
        if not path.exists():
            table = pd.DataFrame(
                workers.map(rank, CANDIDATES), columns=["asset", "median_daily_usdt"]
            )
            table.sort_values("median_daily_usdt", ascending=False).to_csv(path, index=False)
        list(workers.map(fetch, pd.read_csv(path).asset[:30]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    collect(cli.parse_args().folder)
