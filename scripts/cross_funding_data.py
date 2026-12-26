"""Download matched USDT linear perpetuals without API keys."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from scripts.carry_history import H, request

START = int(pd.Timestamp("2026-01-01", tz="UTC").timestamp() * 1000)
HOURS = 50 * 7 * 24
END = START + HOURS * H
VENUES = ("binance", "bybit")
RANKS = Path(__file__).resolve().parents[1] / "docs/adaptive/liquidity.csv"


def assets():
    symbols = pd.read_csv(RANKS).asset
    return [s for s in symbols if s not in {"PEPE", "BONK", "SHIB", "FLOKI", "TON"}][:30]


def funding(venue, symbol):
    """Walk backwards from the newest Bybit event or forwards from Binance."""
    lo, hi = START, END - 1
    rows = []
    while lo <= hi:
        if venue == "bybit":
            batch = request(
                "https://api.bybit.com/v5/market/funding/history",
                {"category": "linear", "symbol": symbol, "endTime": hi, "limit": 200},
            )
            if not batch:
                break
            part = [(int(r["fundingRateTimestamp"]), r["fundingRate"], "") for r in batch]
            if max(x[0] for x in part) > hi:
                raise ValueError("Invalid Bybit cursor")
            hi = min(x[0] for x in part) - 1
        else:
            batch = request(
                "https://fapi.binance.com/fapi/v1/fundingRate",
                {"symbol": symbol, "startTime": lo, "endTime": hi, "limit": 1000},
            )
            if not batch:
                break
            part = [
                (int(r["fundingTime"]), r["fundingRate"], r.get("markPrice", "")) for r in batch
            ]
            if min(x[0] for x in part) < lo:
                raise ValueError("Invalid Binance cursor")
            lo = max(x[0] for x in part) + 1
        rows.extend(x for x in part if START <= x[0] < END)
    return pd.DataFrame(rows, columns=["ms", "rate", "settlement_mark"]).sort_values("ms")


def candles(venue, symbol, kind):
    rows = []
    for t in range(START, END, 1000 * H):
        end = min(t + 1000 * H, END)
        if venue == "binance":
            endpoint = "klines" if kind == "perp" else "markPriceKlines"
            batch = request(
                "https://fapi.binance.com/fapi/v1/" + endpoint,
                {
                    "symbol": symbol,
                    "startTime": t,
                    "endTime": end - 1,
                    "interval": "1h",
                    "limit": 1000,
                },
            )
        else:
            endpoint = "kline" if kind == "perp" else "mark-price-kline"
            batch = request(
                "https://api.bybit.com/v5/market/" + endpoint,
                {
                    "symbol": symbol,
                    "category": "linear",
                    "start": t,
                    "end": end - 1,
                    "interval": "60",
                    "limit": 1000,
                },
            )
        rows.extend((int(r[0]), r[1], r[2], r[3], r[4]) for r in batch)
    return pd.DataFrame(rows, columns=["ms", "open", "high", "low", "close"]).sort_values("ms")


def collect(folder):
    folder.mkdir(exist_ok=True)

    def get(key):
        asset, venue, kind = key
        path = folder / f"{asset}_{venue}_{kind}.csv.gz"
        if path.exists():
            return
        symbol = asset + "USDT"
        df = funding(venue, symbol) if kind == "funding" else candles(venue, symbol, kind)
        if df.empty or df.ms.duplicated().any():
            raise ValueError(key)
        df.to_csv(path, index=False)
        print(*key, len(df), flush=True)

    with ThreadPoolExecutor(6) as pool:
        jobs = [
            pool.submit(get, (a, v, k))
            for k in ("funding", "perp", "mark")
            for a in assets()
            for v in VENUES
        ]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    collect(parser.parse_args().folder)
