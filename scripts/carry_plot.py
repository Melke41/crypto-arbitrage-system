"""Plot daily marked P&L for the funded six-route portfolio."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.carry_study import CAPITAL


def plot(folder):
    frame = pd.read_csv(folder / "equity.csv").iloc[23::24]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="446" viewBox="0 0 960 446" font-family="sans-serif" fill="#1a3348">',
        '<rect width="960" height="446" fill="white"/>',
        '<text x="40" y="36" font-size="22" font-weight="bold">Funding carry | Simulated cumulative net P&amp;L</text>',
        '<text x="40" y="62" font-size="15">USDT · 12,000 starting capital · daily marks after fees and estimated friction</text>',
        '<rect x="700" y="85" width="210" height="255" fill="#f0f5fa"/>',
        '<text x="805" y="250" text-anchor="middle" font-size="14">Final 180 days</text>',
    ]
    for value in [0, 30, 60, 90, 120]:
        y = 310 - 1.55 * value
        svg.append(
            f'<path d="M70 {y}H910" stroke="#d0dce4"/><text x="58" y="{y + 5}" text-anchor="end" font-size="13">{value}</text>'
        )
    for i, label in enumerate(["Jan 1, 2025", "Jun 30", "Dec 27", "Jun 25, 2026", "Dec 21"]):
        x = 70 + i * 210
        svg.append(
            f'<path d="M{x} 85V340" stroke="#d0dce4" stroke-dasharray="3 3"/><text x="{x}" y="363" font-size="13" text-anchor="middle">{label}</text>'
        )
    for i, (name, label, color) in enumerate(
        [
            ("passive", "Longer hold", "#01756c"),
            ("persistence", "Seven-day signal", "#667a92"),
            ("threshold", "3 bp threshold", "#be552a"),
        ]
    ):
        values = np.r_[0, frame[name].values - CAPITAL]
        pts = " ".join(
            f"{70 + 840 * j / (len(values) - 1):.2f},{310 - 1.55 * v:.2f}"
            for j, v in enumerate(values)
        )
        x = 70 + 290 * i
        svg.append(
            f'<polyline points="{pts}" stroke="{color}" stroke-width="2" fill="none"/><text x="{x}" y="409" font-size="16" font-weight="bold" fill="{color}">{label}  {values[-1]:+.2f}</text>'
        )
    (folder / "equity.svg").write_text("\n".join(svg + ["</svg>"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    plot(cli.parse_args().folder)
