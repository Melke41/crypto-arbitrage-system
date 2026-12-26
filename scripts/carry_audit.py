"""Independent price and funding checks using source timestamps and signed cash flows."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.carry_history import ROUTES
from scripts.carry_study import CAPITAL


def source(folder, v, s, field):
    df = pd.read_csv(folder / f"{v}_{s}_{field}.csv.gz")
    return df.set_index(pd.to_datetime(df.ms, unit="ms", utc=True))


def check(folder):
    ledger = pd.read_csv(folder / "trades.csv", parse_dates=["entry", "exit"])
    summary = pd.read_csv(folder / "summary.csv")
    equity = pd.read_csv(folder / "equity.csv", parse_dates=["utc"], index_col="utc")
    events = []
    routes = []
    for v, s in ROUTES:
        spot, perp, mark, fund = (
            source(folder, v, s, key) for key in ("spot", "perp", "mark", "funding")
        )
        money = fund.settlement_mark.fillna(
            pd.Series(mark.open.reindex(fund.index.floor("h")).values, index=fund.index)
        )
        price = perp.open - spot.open
        pfee = 5 if v == "binance" else 5.5
        local = ledger[(ledger.venue == v) & (ledger.symbol == s)]
        passive = local[local.rule == "passive"]
        signals = fund.rate.rolling(21).sum() * 10000
        routes.append(
            {
                "venue": v,
                "symbol": s,
                "settlements": len(fund),
                "positive_pct": 100 * (fund.rate > 0).mean(),
                "max_week_bp": signals.max(),
                "hurdle_bp": 2 * (11 + pfee + 1) + 15,
                "net": passive.net.sum(),
                "net_validation": passive[passive.block == 4].net.sum(),
                "stress": passive.stress_net.sum(),
                "funding": passive.funding.sum(),
                "cost": passive.cost.sum(),
                "basis_gain": passive.basis_gain.sum(),
            }
        )
        for r in local.itertuples():
            q = r.quantity
            inside = (fund.index > r.entry) & (fund.index < r.exit)
            payments = (money * fund.rate * q)[inside]
            assert len(payments) == r.settlements
            for t, amount in payments.items():
                events.append(
                    {
                        "venue": v,
                        "symbol": s,
                        "rule": r.rule,
                        "block": r.block,
                        "utc": t,
                        "rate": fund.rate[t],
                        "mark": money[t],
                        "payment": amount,
                    }
                )
            gross = q * (price[r.entry] - price[r.exit]) + payments.sum()
            np.testing.assert_allclose(
                [r.funding, r.basis_gain], [payments.sum(), gross - payments.sum()], atol=1e-7
            )
            for name, a, b in [
                ("net", 11, pfee + 1),
                ("maker_net", 2, 2),
                ("stress_net", 13, pfee + 3),
            ]:
                fees = sum(
                    q * (a * spot.open[t] + b * perp.open[t]) / 10000 for t in [r.entry, r.exit]
                )
                np.testing.assert_allclose(gross - fees, getattr(r, name), atol=1e-7)
    for name in equity:
        totals = summary[(summary.period == "all") & (summary.rule == name)].iloc[0]
        np.testing.assert_allclose(
            [equity[name].iloc[-1] - CAPITAL, ledger[ledger.rule == name].net.sum()],
            totals.net,
            atol=1e-7,
        )
    # Supplemental sensitivity. Cap each passive sleeve at its own available
    # cash, including actual entry costs. Retain the identical trade schedule.
    capped = []
    for (v, s), sleeve in ledger[ledger.rule == "passive"].groupby(["venue", "symbol"]):
        balance = 2000.0
        for r in sleeve.sort_values("block").itertuples():
            entry_cost = (
                r.quantity
                * (11 * r.spot_entry + (6 if v == "binance" else 6.5) * r.perp_entry)
                / 10000
            )
            need = r.allocated + entry_cost
            scale = min(1.0, balance / need)
            capped.append(
                {
                    "venue": v,
                    "symbol": s,
                    "block": r.block,
                    "balance": balance,
                    "needed": need,
                    "scale": scale,
                    "capped_net": r.net * scale,
                }
            )
            balance += r.net * scale
    return {
        "payments": pd.DataFrame(events),
        "routes": pd.DataFrame(routes),
        "capital": pd.DataFrame(capped),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    for name, table in check(folder).items():
        table.to_csv(folder / (name + ".csv"), index=False)
        print(name, len(table))
