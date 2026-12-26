"""Offline hourly comparison of fixed and rolling hedge ratios."""

import argparse
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from src.strategies.pair_model import estimate, integration_test, spread

WEEK = 168
TRAIN = 13 * WEEK
PAIRS = [("ETH", "BTC", 0.055), ("SOL", "ETH", 0.065)]
GROSS = 1000
ENTRY, EXIT, STOP = 2.2, 0.4, 4.0
ALPHA = 0.05 / len(PAIRS)


def load(path):
    data = pd.read_csv(path)
    if (
        len(data) < TRAIN + WEEK
        or len(data) % WEEK
        or not (data.ms.diff().iloc[1:] == 3600000).all()
    ):
        raise ValueError("Expected consecutive hourly bars in whole weeks")
    data.index = pd.to_datetime(data.pop("ms"), unit="ms", utc=True)
    if not np.isfinite(data.values).all() or (data.values <= 0).any():
        raise ValueError("Invalid prices")
    return data


def simulate(model, log_prices, opens, times, require_reset=False):
    """One position per pair. Signal at close i, fill at open i+1."""
    z = model.z(*log_prices.T)
    position = None
    armed = True
    trades = []
    weights = np.array([1.0, -model.beta]) / (1 + model.beta)
    for i, signal in enumerate(z[:-1]):
        fill = i + 1
        last = fill == len(z) - 1
        if position is None:
            if abs(signal) <= EXIT:
                armed = True
            if armed and not last and ENTRY <= abs(signal) < STOP:
                direction = -np.sign(signal)
                quantity = direction * GROSS * weights / opens[fill]
                position = (fill, quantity, np.sign(signal))
            continue
        start, qty, sign = position
        signed = sign * signal
        reason = (
            "stop"
            if signed >= STOP
            else "target"
            if signed <= EXIT
            else "week_end"
            if last
            else None
        )
        if reason is None:
            continue
        gross = float(qty @ (opens[fill] - opens[start]))
        turnover = float(np.abs(qty) @ (opens[fill] + opens[start]))
        trades.append(
            {
                "entry": times[start],
                "exit": times[fill],
                "hours": fill - start,
                "entry_z": z[start - 1],
                "exit_z": signal,
                "reason": reason,
                "gross": gross,
                "turnover": turnover,
                "net_10bp": gross - turnover * 0.001,
                "net_1bp": gross - turnover * 0.0001,
                "net_12bp": gross - turnover * 0.0012,
            }
        )
        armed = not require_reset or abs(signal) <= EXIT
        position = None
    return trades


def study(data, require_reset=False):
    prices = {s: np.log(data[s + "USDT_close"].to_numpy()) for s in ("ETH", "BTC", "SOL")}
    fits = []
    trades = []
    for t in range(TRAIN, len(data), WEEK):
        past = {s: x[t - TRAIN : t] for s, x in prices.items()}
        tests = {s: integration_test(x) for s, x in past.items()}
        future = data.iloc[t : t + WEEK]
        for a, b, fixed in PAIRS:
            pair = a + "-" + b
            dyn, p = estimate(past[a], past[b])
            ok = all(tests[s][0] > 0.05 and tests[s][1] < 0.05 for s in (a, b))
            eligible = ok and p < ALPHA and dyn.beta > 0
            fits.append(
                dict(
                    week=data.index[t],
                    pair=pair,
                    train_last=data.index[t - 1],
                    fixed=fixed,
                    **asdict(dyn),
                    eg_p=p,
                    level_a=tests[a][0],
                    diff_a=tests[a][1],
                    level_b=tests[b][0],
                    diff_b=tests[b][1],
                    i1_screen=ok,
                    eligible=eligible,
                )
            )
            models = {"fixed": spread(past[a], past[b], fixed)}
            if dyn.beta > 0:
                models["dynamic"] = dyn
            if eligible:
                models["screened"] = dyn
            test_logs = np.column_stack((prices[a][t : t + WEEK], prices[b][t : t + WEEK]))
            opens = future[[a + "USDT_open", b + "USDT_open"]].to_numpy()
            for name, model in models.items():
                for row in simulate(model, test_logs, opens, future.index, require_reset):
                    trades.append(
                        dict(week=data.index[t], pair=pair, model=name, beta=model.beta, **row)
                    )
    return pd.DataFrame(fits), pd.DataFrame(trades)


def summarize(fits, trades):
    rows = []
    for name in ("fixed", "dynamic", "screened"):
        active = {"fixed": fits, "dynamic": fits[fits.beta > 0], "screened": fits[fits.eligible]}[
            name
        ]
        for pair in [*fits.pair.unique(), "all"]:
            sub = trades if trades.empty else trades[trades.model == name]
            weeks = active
            if pair != "all":
                weeks = active[active.pair == pair]
                if not sub.empty:
                    sub = sub[sub.pair == pair]
            row = {
                "model": name,
                "pair": pair,
                "eligible_pair_weeks": len(weeks),
                "trades": len(sub),
            }
            for col in ["gross", "net_10bp", "net_1bp", "net_12bp"]:
                row[col] = sub[col].sum() if len(sub) else 0.0
            if len(sub):
                row.update(
                    wins_10bp=(sub.net_10bp > 0).sum(),
                    break_even_bp=row["gross"] / sub.turnover.sum() * 10000,
                )
            rows.append(row)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--require-reset", action="store_true")
    args = parser.parse_args()
    folder = args.folder
    prefix = "reset_" if args.require_reset else ""
    fits, trades = study(load(folder / "hourly.csv"), args.require_reset)
    summary = summarize(fits, trades)
    for name, table in [("fits", fits), ("trades", trades), ("summary", summary)]:
        table.to_csv(folder / (prefix + name + ".csv"), index=False)
    print(summary.round(3).to_string(index=False))
