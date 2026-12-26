"""Public Binance data for a historical liquidity-ranked universe."""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

POOL = [
    "BTC",
    "ETH",
    "SOL",
    "XRP",
    "DOGE",
    "ADA",
    "BNB",
    "AVAX",
    "TRX",
    "LINK",
    "DOT",
    "LTC",
    "BCH",
    "UNI",
    "XLM",
    "NEAR",
    "ATOM",
    "FIL",
    "ETC",
    "AAVE",
    "SUI",
    "APT",
    "ARB",
    "OP",
    "INJ",
    "RENDER",
    "FET",
    "ICP",
    "HBAR",
    "ALGO",
    "VET",
    "EGLD",
    "SHIB",
    "PEPE",
    "WIF",
    "BONK",
    "FLOKI",
    "SEI",
    "TIA",
    "GRT",
    "LDO",
    "CRV",
    "RUNE",
    "STX",
    "JUP",
    "TON",
    "WLD",
]
START = pd.Timestamp("2025-01-01", tz="UTC")
HOUR = 3600000


def bars(asset, start, count, step):
    first = int(start.timestamp() * 1000)
    interval = "1h" if step == HOUR else "1d"
    for offset in range(0, count, 1000):
        n = min(1000, count - offset)
        t = first + offset * step
        url = (
            f"https://api.binance.com/api/v3/klines?symbol={asset}USDT&interval={interval}"
            f"&startTime={t}&endTime={t + n * step - 1}&limit={n}"
        )
        for retry in range(4):
            try:
                with urlopen(
                    Request(url, headers={"User-Agent": "QuantResearch/1.0"}), timeout=25
                ) as response:
                    rows = json.load(response)
                break
            except OSError:
                if retry == 3:
                    raise
                time.sleep(2**retry)
        if [r[0] for r in rows] != list(range(t, t + n * step, step)) or any(
            r[6] != r[0] + step - 1 for r in rows
        ):
            raise ValueError(f"Missing bars for {asset} at {t}")
        yield from rows


def liquidity(asset):
    rows = bars(asset, START - pd.Timedelta(days=31), 31, 24 * HOUR)
    return asset, float(pd.Series([float(r[7]) for r in rows]).median())


def download(folder):
    folder.mkdir(exist_ok=True)
    with ThreadPoolExecutor(5) as workers:
        ranks = folder / "liquidity.csv"
        if not ranks.exists():
            frame = pd.DataFrame(
                workers.map(liquidity, POOL), columns=["asset", "median_daily_usdt"]
            )
            frame.sort_values("median_daily_usdt", ascending=False).to_csv(ranks, index=False)
        assets = pd.read_csv(ranks).asset[:30].tolist()
        print(assets, flush=True)

        def fetch(asset):
            path = folder / (asset + ".csv.gz")
            if not path.exists():
                values = [(r[0], r[1], r[4]) for r in bars(asset, START, 364 * 24, HOUR)]
                pd.DataFrame(values, columns=["ms", "open", "close"]).to_csv(path, index=False)
            print(asset, flush=True)

        list(workers.map(fetch, assets))


if __name__ == "__main__":
    download(Path(sys.argv[1]))
