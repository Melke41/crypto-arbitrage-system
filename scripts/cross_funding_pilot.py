"""Replay prospective maker attempts. All times are local receipt milliseconds."""

import argparse
import gzip
import json
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

import pandas as pd


def recent(stream, now):
    times, rows = stream
    i = bisect_right(times, now) - 1
    return rows[i] if i >= 0 and now - times[i] <= 500 else None


def attempt(streams, t, buy):
    quote = recent(streams["depth"], t)
    active = recent(streams["depth"], t + 100)
    if not quote or not active:
        return {"outcome": "stale_entry"}
    side = "b" if buy else "a"
    opposite = "a" if buy else "b"
    limit = float(quote[side][0][0])
    sign = 1 if buy else -1
    if sign * (limit - float(active[opposite][0][0])) >= 0:
        return {"outcome": "post_only_reject"}
    book = {float(px): float(qty) for px, qty in active[side]}
    if limit not in book and sign * (limit - float(active[side][-1][0])) < 0:
        return {"outcome": "off_book"}
    ahead = book.get(limit, 0.0)
    size = 900 / limit
    fill = 0.0
    times, trades = streams["trades"]
    for i in range(bisect_right(times, t + 100), bisect_right(times, t + 5100)):
        msg = trades[i]
        # Opposing aggressor and exchange execution after assumed activation.
        if msg["m"] != buy or msg["T"] <= t + 100 or msg["T"] > t + 5100:
            continue
        cross = sign * (limit - float(msg["p"]))
        if cross < 0:
            continue
        if cross > 0:
            fill = size
        else:
            volume = float(msg["q"])
            eaten = min(ahead, volume)
            ahead -= eaten
            fill += volume - eaten
        if fill < size:
            continue
        fill_t = times[i]
        hedge = recent(streams["hedge"], fill_t + 250)
        ref = recent(streams["hedge"], fill_t)
        result = {"fill_ms": fill_t, "maker_px": limit, "qty": size}
        if not hedge:
            return {**result, "outcome": "hedge_stale"}
        # Long Binance sells at Bybit bid. Short Binance buys at Bybit ask.
        px, depth = map(float, hedge[side][0][:2])
        result.update(
            hedge_px=px, hedge_depth=depth, entry_basis_bp=sign * (px / limit - 1) * 10000
        )
        if ref:
            result["adverse_bp"] = sign * (1 - px / float(ref[side][0][0])) * 10000
        return {**result, "outcome": "hedged" if depth >= size else "hedge_thin"}
    return {"outcome": "partial" if fill else "expired", "partial_qty": fill}


def pilot(folder):
    ranking = pd.read_csv(folder / "live_rank.csv").head(6)
    events = defaultdict(lambda: defaultdict(lambda: ([], [])))
    with gzip.open(folder / "pilot.gz", "rt") as f:
        for line in f:
            stamp, kind, raw = line.split(" ", 2)
            message = json.loads(raw)
            if "data" not in message:
                continue
            data = message["data"]
            asset = data["s"].removesuffix("USDT")
            times, rows = events[asset][kind]
            if times and int(stamp) < times[-1]:
                raise ValueError("Clock reversal")
            times.append(int(stamp))
            rows.append(data)
    start = min(s["depth"][0][0] for s in events.values()) + 3000
    if (
        start < ranking.asof_ms.max()
        or max(s["depth"][0][-1] for s in events.values()) < start + 300000
    ):
        raise ValueError("Incomplete capture")
    out = []
    for r in ranking.itertuples():
        for t in range(start, start + 300000, 10000):
            out.append(
                {
                    "utc": pd.to_datetime(t, unit="ms", utc=True),
                    "asset": r.asset,
                    "gap_bp": r.gap_bp,
                    **attempt(events[r.asset], t, r.gap_bp < 0),
                }
            )
    return pd.DataFrame(out)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder
    df = pilot(folder)
    df.to_csv(folder / "attempts.csv", index=False)
    print(pd.crosstab(df.asset, df.outcome).to_string())
