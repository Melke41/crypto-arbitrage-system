"""Download aligned public Binance spot hourly bars for the Phase 2 study."""

import json
import sys
import time
from datetime import UTC, datetime, timedelta
from urllib.request import Request, urlopen

import pandas as pd

HOUR = 3600000
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")


def history(symbol, start, end):
    rows = []
    while start < end:
        stop = min(start + 1000 * HOUR, end)
        url = (
            f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval=1h"
            f"&startTime={start}&endTime={stop - 1}&limit=1000"
        )
        for attempt in range(3):
            try:
                with urlopen(
                    Request(url, headers={"User-Agent": "QuantResearch/1.0"}), timeout=25
                ) as response:
                    bars = json.load(response)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
        if [b[0] for b in bars] != list(range(start, stop, HOUR)) or any(
            b[6] != b[0] + HOUR - 1 for b in bars
        ):
            raise ValueError(f"Incomplete hourly batch for {symbol} from {start}")
        rows.extend((b[0], b[1], b[4]) for b in bars)
        start = stop
    return pd.DataFrame(rows, columns=["ms", symbol + "_open", symbol + "_close"]).set_index("ms")


if __name__ == "__main__":
    end = datetime.fromisoformat(sys.argv[1]).replace(tzinfo=UTC)
    if end > datetime.now(UTC) or end.hour or end.minute or end.second or end.microsecond:
        raise ValueError("Provide a completed UTC date")
    start = end - timedelta(weeks=52)
    frames = []
    for symbol in SYMBOLS:
        frames.append(history(symbol, int(start.timestamp() * 1000), int(end.timestamp() * 1000)))
        print(symbol, len(frames[-1]), flush=True)
    pd.concat(frames, axis=1).to_csv(sys.argv[2])
