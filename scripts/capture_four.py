"""Public snapshots only. No account or trading client."""

import asyncio
import gzip
import json
import sys
import time
from collections import Counter

import websockets

SPOT = ["BTC-USDT", "ETH-USDT", "SOL-USDT", "ETH-BTC"]
SWAP = "BTC-USDT-SWAP"
STREAMS = "/".join(s.replace("-", "").lower() + "@depth10@100ms" for s in SPOT)
URLS = {
    "binance": "wss://stream.binance.com:443/stream?streams=" + STREAMS,
    "okx": "wss://ws.okx.com:443/ws/v5/public",
}
ARGS = [{"channel": "books5", "instId": s} for s in SPOT + [SWAP]] + [
    {"channel": c, "instId": SWAP} for c in ["funding-rate", "mark-price"]
]


async def collect(venue, output, counts):
    while True:
        try:
            async with websockets.connect(URLS[venue], close_timeout=1) as ws:
                if venue == "okx":
                    await ws.send(json.dumps({"op": "subscribe", "args": ARGS}))
                while True:
                    raw = await asyncio.wait_for(ws.recv(), 15)
                    now = time.time_ns() // 1000000
                    msg = json.loads(raw)
                    if "event" in msg:
                        if msg["event"] == "error":
                            raise ValueError(msg)
                        continue
                    if venue == "okx":
                        key = msg["arg"]["instId"] + "/" + msg["arg"]["channel"]
                    else:
                        key = msg["stream"].split("@")[0]
                    counts[venue + " " + key] += 1
                    output.write(f"{now} {venue} {raw}\n")
        except (OSError, websockets.WebSocketException, ValueError) as exc:
            print(venue, repr(exc), flush=True)
            output.write(f"{int(time.time() * 1000)} {venue} null\n")
            await asyncio.sleep(1)


async def capture(path, seconds):
    counts = Counter()
    with gzip.open(path, "xt", compresslevel=1) as out:
        tasks = [asyncio.create_task(collect(v, out, counts)) for v in URLS]
        start = time.monotonic()
        try:
            while time.monotonic() - start < seconds:
                await asyncio.sleep(min(10, max(0, seconds - (time.monotonic() - start))))
                out.flush()
                print(round(time.monotonic() - start, 2), dict(counts), flush=True)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(capture(sys.argv[1], int(sys.argv[2])))
