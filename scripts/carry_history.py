"""Download public hourly bars and settled funding, without account access."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

START = 1735689600000
H = 3600000
DAYS = 720
END = START + DAYS * 24 * H
ROUTES = [(v, s + "USDT") for v in ("binance", "bybit") for s in ("BTC", "ETH", "SOL")]
FIELDS = ["spot", "perp", "mark", "funding"]


def request(url, params):
    for attempt in range(5):
        try:
            req = Request(
                url + "?" + urlencode(params), headers={"User-Agent": "MarketResearch/1.0"}
            )
            with urlopen(req, timeout=25) as response:
                res = json.load(response)
            if isinstance(res, dict):
                if res.get("retCode") != 0:
                    raise ValueError(str(res)[:200])
                return res["result"]["list"]
            return res
        except (OSError, ValueError):
            if attempt == 4:
                raise
            time.sleep(2**attempt)


def fetch(folder, venue, symbol, field):
    path = folder / f"{venue}_{symbol}_{field}.csv.gz"
    if path.exists():
        return
    funding = field == "funding"
    step = H * (640 if funding else 1000)
    rows = []
    for t in range(START, END, step):
        stop = min(t + step, END)
        if venue == "binance":
            url = {
                "spot": "https://api.binance.com/api/v3/klines",
                "perp": "https://fapi.binance.com/fapi/v1/klines",
                "mark": "https://fapi.binance.com/fapi/v1/markPriceKlines",
                "funding": "https://fapi.binance.com/fapi/v1/fundingRate",
            }[field]
            params = {"symbol": symbol, "startTime": t, "endTime": stop - 1, "limit": 1000}
            if not funding:
                params["interval"] = "1h"
        else:
            kind = {
                "spot": "kline",
                "perp": "kline",
                "mark": "mark-price-kline",
                "funding": "funding/history",
            }[field]
            url = "https://api.bybit.com/v5/market/" + kind
            params = {"category": "spot" if field == "spot" else "linear", "symbol": symbol}
            if funding:
                params.update(startTime=t, endTime=stop - 1, limit=200)
            else:
                params.update(start=t, end=stop - 1, interval="60", limit=1000)
        batch = request(url, params)
        if funding:
            if len(batch) >= params["limit"]:
                raise ValueError("Truncated funding history")
            for r in batch:
                ms = int(r["fundingTime" if venue == "binance" else "fundingRateTimestamp"])
                rows.append((ms, r["fundingRate"], r.get("markPrice", "")))
        else:
            if sorted(int(r[0]) for r in batch) != list(range(t, stop, H)):
                raise ValueError(f"Missing {venue} {symbol} {field} {t} {len(batch)}")
            rows.extend((int(r[0]), r[1], r[2], r[3], r[4]) for r in batch)
    cols = ["ms", "rate", "settlement_mark"] if funding else ["ms", "open", "high", "low", "close"]
    df = pd.DataFrame(rows, columns=cols).sort_values("ms")
    if df.ms.duplicated().any() or not df.ms.between(START, END - 1).all():
        raise ValueError("Unexpected time grid")
    df.to_csv(path, index=False)
    print(path.name, len(df), flush=True)


def collect(folder):
    folder.mkdir(exist_ok=True)
    with ThreadPoolExecutor(5) as pool:
        jobs = [pool.submit(fetch, folder, v, s, f) for f in FIELDS for v, s in ROUTES]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    collect(parser.parse_args().folder)
