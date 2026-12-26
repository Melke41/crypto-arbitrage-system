"""Replay the frozen Phase 2B.3–6 study. No account, exchange or order access."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.adaptive_history import CANDIDATES, COUNT, START, available
from scripts.phase2b import CASH, MODES, N, metrics, screen
from src.strategies.adaptive import Forecast, forecasts

STEP = 720
METHODS = ("static", "kalman", "ou", "full")


def load(folder):
    ranks = pd.read_csv(folder / "liquidity.csv")
    if sorted(ranks.asset) != CANDIDATES or not ranks.median_daily_usdt.gt(0).all():
        raise ValueError("Invalid candidate list")
    index = pd.date_range(START, periods=COUNT, freq="h")
    opens, logs = {}, {}
    for sym in sorted(ranks.nlargest(30, "median_daily_usdt").asset):
        bars = pd.read_csv(folder / f"{sym}.csv.gz")
        if not pd.DatetimeIndex(pd.to_datetime(bars.ms, unit="ms", utc=True)).equals(
            index[: available(sym)]
        ):
            raise ValueError(f"Incomplete series {sym}")
        if not np.isfinite(bars.values).all() or (bars.values <= 0).any():
            raise ValueError("Bad prices")
        opens[sym] = pd.Series(bars.open.to_numpy(), index=index[: available(sym)])
        logs[sym] = pd.Series(np.log(bars.close.to_numpy()), index=index[: available(sym)])
    return pd.DataFrame(opens, index=index), pd.DataFrame(logs, index=index)


def execute(logs, opens, signals, regime):
    marks = np.zeros(len(logs))
    rows = []
    counts = Counter()
    armed = True
    pos = None
    for i in range(1, len(logs) - 1):
        fill = i + 1
        last = fill == len(logs) - 1
        f = signals[i]
        if pos is None:
            if abs(f.z) <= 0.4:
                armed = True
            if not (armed and not last and abs(signals[i - 1].z) < 2.2 <= abs(f.z) < 4):
                continue
            counts["crossings"] += 1
            if f.beta <= 0:
                counts["beta_rejected"] += 1
            elif not f.timing:
                counts["ou_rejected"] += 1
            elif regime and not f.regime:
                counts["regime_rejected"] += 1
            else:
                sign = np.sign(f.z)
                qty = -sign * 1000 * np.array([1, -f.beta]) / (1 + f.beta) / opens[fill]
                pos = fill, qty, sign, f
            continue
        start, qty, sign, entry = pos
        # Freeze the entry hedge to prevent apparent reversion due to model drift.
        z = (logs[i, 0] - entry.beta * logs[i, 1] - entry.center) / entry.scale
        if sign * z <= 0.4:
            reason = "target"
        elif sign * z >= 4:
            reason = "stop"
        elif fill - start >= 168:
            reason = "timeout"
        elif last:
            reason = "block_end"
        else:
            continue
        costs = opens[[start, fill]] @ abs(qty)
        turnover = costs.sum()
        gross = (opens[fill] - opens[start]) @ qty
        marks[start + 1 : fill + 1] += np.diff(opens[start : fill + 1], axis=0) @ qty
        marks[[start, fill]] -= 0.001 * costs
        rows.append(
            {
                "start": start,
                "end": fill,
                "hours": fill - start,
                "reason": reason,
                "entry_z": entry.z,
                "exit_z": z,
                "beta": entry.beta,
                "half_life": entry.half_life,
                "decay_hours": entry.decay_hours,
                "edge_bp": entry.edge_bp,
                "gross": gross,
                "turnover": turnover,
                "net_10bp": gross - 0.001 * turnover,
                "net_1bp": gross - 0.0001 * turnover,
                "net_12bp": gross - 0.0012 * turnover,
            }
        )
        pos = None
        armed = abs(f.z) <= 0.4
    return rows, marks, counts


def study(opens, logs):
    screens = []
    trades = []
    funnels = []
    curves = {}
    results = []
    for k, t in enumerate(range(N, len(logs), STEP), 1):
        prior = logs.iloc[t - N : t]
        selection = screen(prior.dropna(axis=1))
        selection["fold"] = k
        selection["test_start"] = logs.index[t]
        selection["bonferroni"] = selection.p < 0.05 / (9 * 435)
        screens.append(selection)
        times = logs.index[t : t + STEP]
        buckets = {(m, v): ([], np.zeros(len(times))) for m in MODES for v in METHODS}
        for pair in selection[selection.corrected | selection.exploratory].itertuples():
            names = [pair.a, pair.b]
            hist = logs.iloc[t - N : t + STEP][names].to_numpy()
            if not np.isfinite(hist).all():
                raise ValueError(
                    "Selected instrument has missing test prices. Review exposure before reporting."
                )
            x = hist[N:]
            px = opens.iloc[t : t + STEP][names].to_numpy()
            stream = forecasts(hist)
            stream["full"] = stream["ou"]
            stream["static"] = [
                Forecast(pair.beta, pair.center, pair.sigma, z)
                for z in (x[:, 0] - pair.beta * x[:, 1] - pair.center) / pair.sigma
            ]
            for method in METHODS:
                rows, delta, counts = execute(x, px, stream[method], method == "full")
                for mode in MODES:
                    if not getattr(pair, mode):
                        continue
                    tag = {"fold": k, "mode": mode, "method": method, "pair": "-".join(names)}
                    funnels.append(
                        {
                            **tag,
                            **{
                                key: counts[key]
                                for key in (
                                    "crossings",
                                    "beta_rejected",
                                    "ou_rejected",
                                    "regime_rejected",
                                )
                            },
                            "trades": len(rows),
                        }
                    )
                    collected, total = buckets[mode, method]
                    total += delta
                    for row in rows:
                        r = row.copy()
                        collected.append(
                            {
                                **tag,
                                "entry": times[r.pop("start")],
                                "exit": times[r.pop("end")],
                                **r,
                            }
                        )
        for (mode, method), (rows, delta) in buckets.items():
            trades.extend(rows)
            results.append(
                {"period": str(k), "mode": mode, "method": method, **metrics(rows, delta)}
            )
            curves.setdefault((mode, method), []).append(delta)
    equity = pd.DataFrame(index=logs.index[N:])
    for (mode, method), deltas in curves.items():
        equity[mode + "_" + method] = CASH + np.concatenate(deltas).cumsum()
        for label, lo, hi in [("initial", 1, 6), ("validation", 7, 9), ("all", 1, 9)]:
            rows = [
                r
                for r in trades
                if r["mode"] == mode and r["method"] == method and lo <= r["fold"] <= hi
            ]
            changes = np.concatenate(deltas[lo - 1 : hi])
            results.append(
                {"period": label, "mode": mode, "method": method, **metrics(rows, changes)}
            )
    return {
        "screens": pd.concat(screens, ignore_index=True),
        "summary": pd.DataFrame(results),
        "trades": pd.DataFrame(trades),
        "filters": pd.DataFrame(funnels),
        "equity": equity.rename_axis("utc").reset_index(),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder
    output = study(*load(folder))
    for name, table in output.items():
        table.to_csv(folder / (name + ".csv"), index=False)
    print(output["summary"].tail(24).round(3).to_string(index=False))
