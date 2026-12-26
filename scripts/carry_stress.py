"""Post-study sensitivity to passive entry date. No independent observations implied."""

import argparse
from pathlib import Path

import pandas as pd

from scripts.carry_study import BLOCK, PERP_BP, ROUTES, forecasts, load, replay


def stagger(folder):
    records = []
    for v, s in ROUTES:
        m = load(folder, v, s)
        signal = forecasts(m)
        for start in range(0, len(m) - BLOCK + 1, 30 * 24):
            ix = slice(start, start + BLOCK)
            (row,) = replay(m.iloc[ix], signal.iloc[ix], "passive", PERP_BP[v])[0]
            records.append({"venue": v, "symbol": s, **row})
    f = pd.DataFrame(records)
    f.to_csv(folder / "staggered.csv", index=False)
    return f.groupby("entry")[["net", "stress_net", "funding", "cost", "basis_gain"]].sum()


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    folder = cli.parse_args().folder
    runs = stagger(folder)
    runs.to_csv(folder / "windows.csv")
    print(runs.describe().round(2))
    print((runs > 0).sum())
