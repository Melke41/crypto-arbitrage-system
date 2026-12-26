"""Record prospective public market data for the maker execution diagnostic."""

import argparse
import asyncio
import gzip
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import websockets

from scripts.cross_funding_data import VENUES, H, assets, request


def snapshot(folder):
    now = int(time.time() * 1000)

    def get(item):
        asset, v = item
        symbol = asset + "USDT"
        params = {"symbol": symbol, "startTime": now - 168 * H, "endTime": now, "limit": 200}
        if v == "binance":
            data = request("https://fapi.binance.com/fapi/v1/fundingRate", params)
        else:
            data = request(
                "https://api.bybit.com/v5/market/funding/history", dict(params, category="linear")
            )
        if not 21 <= len(data) < 200:
            raise ValueError((asset, v, len(data)))
        return [
            (
                asset,
                v,
                int(row.get("fundingTime", row.get("fundingRateTimestamp"))),
                float(row["fundingRate"]),
            )
            for row in data
        ]

    with ThreadPoolExecutor(5) as pool:
        rows = [
            row
            for part in pool.map(get, [(a, v) for a in assets() for v in VENUES])
            for row in part
        ]
    df = pd.DataFrame(rows, columns=["asset", "venue", "ms", "rate"])
    df.to_csv(folder / "live_rates.csv", index=False)
    table = df.groupby(["asset", "venue"]).rate.sum().unstack() * 10000
    table["gap_bp"] = table.binance - table.bybit
    table["asof_ms"] = now
    table = table.sort_values("gap_bp", key=abs, ascending=False)
    table.to_csv(folder / "live_rank.csv")
    print(table.head(6), flush=True)
    return [a + "USDT" for a in table.index[:6]]


async def record(folder, symbols, seconds):
    feeds = {
        "depth": "wss://fstream.binance.com/public/stream?streams="
        + "/".join(s.lower() + "@depth5@100ms" for s in symbols),
        "trades": "wss://fstream.binance.com/market/stream?streams="
        + "/".join(s.lower() + "@aggTrade" for s in symbols),
        "hedge": "wss://stream.bybit.com/v5/public/linear",
    }
    with gzip.open(folder / "pilot.gz", "xt", compresslevel=1) as file:

        async def stream(name, url):
            async with websockets.connect(url, close_timeout=1) as ws:
                if name == "hedge":
                    await ws.send(
                        json.dumps(
                            {"op": "subscribe", "args": ["orderbook.1." + s for s in symbols]}
                        )
                    )
                while True:
                    raw = await asyncio.wait_for(ws.recv(), 30)
                    file.write(f"{time.time_ns() // 1000000} {name} {raw}\n")

        tasks = [asyncio.create_task(stream(n, u)) for n, u in feeds.items()]
        try:
            done, _ = await asyncio.wait(
                tasks, timeout=seconds + 8, return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder
    folder.mkdir(exist_ok=True)
    if (folder / "pilot.gz").exists():
        raise FileExistsError("Use a new capture folder")
    asyncio.run(record(folder, snapshot(folder), 300))
