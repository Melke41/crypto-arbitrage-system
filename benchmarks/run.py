"""Compare two offline cross-exchange scanners on the same predecoded books."""

import argparse
import ctypes as ct
import gzip
import json
import math
import platform
import subprocess
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from statistics import median
from time import perf_counter_ns as clock

LOTS = (1000, 10000, 100000)
BUDGET = 1000 * 100 * 10**8
SLOTS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
LABELS = (
    "stale",
    "no_gap",
    "size_or_depth",
    "depth_erased_spread",
    "fees_erased_spread",
    "below_threshold",
    "qualified",
)
BLOCK = 128
REPEATS = 10


def fixed(value, scale):
    x = Decimal(value) * scale
    if x <= 0 or x != int(x) or x > 10**16:
        raise ValueError("Unsupported level precision or size")
    return int(x)


def load(folder):
    # This benchmark deliberately pins the six instruments and recorded lot sizes.
    rules = json.loads((folder / "filters.json").read_text())
    lots = {(r["venue"], r["native"].replace("-", "")): fixed(r["lot"], 10**8) for r in rules}
    for symbol, step in zip(SLOTS, LOTS, strict=True):
        if lots["BINANCE", symbol] != step or step % lots["OKX", symbol]:
            raise ValueError("Unexpected lot grid")
    events = []
    seq = [-1] * 6
    start = None
    total = 0
    with gzip.open(folder / "books.gz", "rt") as stream:
        for line in stream:
            ts, venue, payload = line.split(" ", 2)
            t = int(ts)
            if start is None:
                start = t
            if t - start >= 900000:
                break
            total += 1
            msg = json.loads(payload)
            if msg is None or venue not in ("binance", "okx"):
                raise ValueError("Expected uninterrupted two-venue capture")
            if venue == "okx":
                if msg["arg"]["channel"] != "books5":
                    continue
                name = msg["arg"]["instId"].replace("-", "")
                data = msg["data"][0]
                number = data["seqId"]
            else:
                name = msg["stream"].split("@")[0].upper()
                data = msg["data"]
                number = data["lastUpdateId"]
            if name not in SLOTS:
                continue
            slot = 2 * SLOTS.index(name) + int(venue == "okx")
            if number <= seq[slot]:
                continue
            seq[slot] = number
            sides = []
            for side in ("bids", "asks"):
                levels = tuple((fixed(x[0], 100), fixed(x[1], 10**8)) for x in data[side])
                if not 1 <= len(levels) <= 10:
                    raise ValueError("Unsupported depth")
                prices = [x[0] for x in levels]
                if prices != sorted(set(prices), reverse=side == "bids"):
                    raise ValueError("Unsorted depth")
                sides.append(levels)
            bids, asks = sides
            if bids[0][0] >= asks[0][0] or (events and events[-1][0] > t):
                raise ValueError("Crossed or out-of-order book")
            # Bound all price ratios per instrument for native signed arithmetic.
            lo, hi = ((10_000, 100_000), (500, 5000), (10, 300))[slot // 2]
            if bids[-1][0] < lo * 100 or asks[-1][0] > hi * 100:
                raise ValueError("Outside benchmark price bounds")
            events.append((t, slot, bids, asks))
        else:
            raise ValueError("Incomplete recording")
    return total, events


def walk(levels, qty):
    value = 0
    for price, size in levels:
        fill = min(qty, size)
        value += fill * price
        qty -= fill
        if not qty:
            return value
    return 0


def update(e, books, fee):
    t, slot, _, _ = e
    books[slot] = e
    other = books[slot ^ 1]
    if other is None or t - other[0] > 250:
        return 0
    buy, sell = e[3], other[2]
    if buy[0][0] >= sell[0][0]:
        buy, sell = other[3], e[2]
    if buy[0][0] >= sell[0][0]:
        return 1
    step = LOTS[slot // 2]
    qty = BUDGET // buy[0][0] // step * step
    cost = walk(buy, qty)
    proceeds = walk(sell, qty)
    if not cost or not proceeds:
        return 2
    if proceeds <= cost:
        return 3
    net = (proceeds - cost) * 10000 - fee * (cost + proceeds)
    if net <= 0:
        return 4
    return 5 if net < 15 * cost else 6


def python_scan(events, fee, out, times=None):
    books = [None] * 6
    block = BLOCK if times is not None else len(events)
    for start in range(0, len(events), block):
        end = min(start + block, len(events))
        if times is not None:
            tick = clock()
        for i in range(start, end):
            out[i] = update(events[i], books, fee)
        if times is not None:
            times[start // block] = clock() - tick


def native_scan(directory, events):
    lib = Path(directory) / "scan.so"
    subprocess.run(
        [
            "g++",
            "-std=c++17",
            "-O3",
            "-shared",
            "-fPIC",
            "-Wall",
            "-Wextra",
            str(Path(__file__).with_name("cross.cpp")),
            "-o",
            str(lib),
        ],
        check=True,
    )
    fn = ct.CDLL(str(lib)).replay
    i64 = ct.c_int64
    fn.argtypes = [ct.c_void_p, i64, i64, ct.c_void_p, i64, ct.POINTER(i64)]
    fn.restype = None
    packed = ((i64 * 42) * len(events))()
    for row, (t, slot, bids, asks) in zip(packed, events, strict=True):
        row[0], row[1] = t, slot
        for offset, levels in ((2, bids), (22, asks)):
            for j, (price, size) in enumerate(levels):
                row[offset + j * 2], row[offset + j * 2 + 1] = price, size

    def run(fee, out, times=None):
        buf = (ct.c_ubyte * len(out)).from_buffer(out)
        fn(packed, len(events), fee, buf, BLOCK if times is not None else len(events), times)

    return run


def verify(folder, events, run):
    results = {}
    for fee, file in [(10, "results.json"), (1, "low-fees.json")]:
        expected = json.loads((folder / file).read_text())["cross"]
        py, cpp = bytearray(len(events)), bytearray(len(events))
        python_scan(events, fee, py)
        run(fee, cpp)
        if py != cpp:
            raise ValueError(
                f"Decision mismatch at event {next(i for i in range(len(py)) if py[i] != cpp[i])}"
            )
        counts = Counter(LABELS[x] for x in py)
        # Non-crossed books allow at most one positive direction per fresh pair.
        fresh = len(events) - counts["stale"]
        if (
            fresh != expected["fresh_pairs"]
            or fresh + counts["no_gap"] != expected["no_positive_quote"]
            or any(counts[key] != expected.get(key, 0) for key in LABELS[2:])
        ):
            raise ValueError("Archived strategy counts disagree")
        results[fee] = dict(counts)
    return results


def measure(events, run, rounds):
    n = len(events)
    outputs = [bytearray(n), bytearray(n)]
    scans = [
        lambda times: python_scan(events, 10, outputs[0], times),
        lambda times: run(10, outputs[1], times),
    ]
    durations = [[], []]
    blocks = [[], []]
    for r in range(rounds + 3):
        for j in (0, 1) if r % 2 else (1, 0):
            tick = clock()
            for _ in range(REPEATS):
                scans[j](None)
            elapsed = (clock() - tick) / REPEATS
            if r >= 3:
                durations[j].append(elapsed)
        if outputs[0] != outputs[1]:
            raise ValueError("Timed replay mismatch")
    for r in range(5):
        for j in range(2):
            times = (ct.c_int64 * math.ceil(n / BLOCK))()
            scans[j](times)
            blocks[j].extend(times[: n // BLOCK])
    result = {}
    for j, name in enumerate(("python", "cpp")):
        ordered = sorted(blocks[j])
        mid = median(durations[j])
        result[name] = {
            "median_ms": mid / 1e6,
            "events_per_second": round(n * 1e9 / mid),
            "block_us": {
                str(p): ordered[math.ceil(p * len(ordered) / 100) - 1] / 1000 for p in (50, 95, 99)
            },
            "runs_ns": durations[j],
        }
    result["speedup"] = median(durations[0]) / median(durations[1])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    total, events = load(args.folder)
    with tempfile.TemporaryDirectory() as tmp:
        run = native_scan(tmp, events)
        checks = verify(args.folder, events, run)
        print(
            json.dumps(
                {
                    "python_version": platform.python_version(),
                    "compiler": subprocess.check_output(
                        ["g++", "--version"], text=True
                    ).splitlines()[0],
                    "messages": total,
                    "spot_updates": len(events),
                    "decision_counts": checks,
                    "block_size": BLOCK,
                    "replays_per_round": REPEATS,
                    "timings": measure(events, run, 21),
                },
                indent=2,
            )
        )
