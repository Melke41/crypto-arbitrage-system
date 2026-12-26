"""One-venue, matched-unit, isolated linear perpetual paper accounting."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

BP = 10000
WEEK = 168
BUDGET = 1000.0
MAINT = 0.005
RULES = ("persistence", "threshold", "passive")


@dataclass(frozen=True)
class Costs:
    spot: float
    perp: float

    def charge(self, qty, spot, perp):
        return qty * (self.spot * spot + self.perp * perp) / BP


def forecasts(market):
    """At open t, include only settlements in hours strictly before t."""
    rates = market.rate.fillna(0.0)
    paid = market.rate.notna()
    previous = pd.Series(np.arange(len(rates)), index=rates.index).where(paid).ffill().shift()
    interval = pd.Series(np.arange(len(rates)), index=rates.index) - previous
    return pd.DataFrame(
        {
            "rate": market.rate.shift(),
            "bps8": (market.rate * BP * 8 / interval).shift(),
            "day": rates.rolling(24).sum().shift() * BP,
            "week": rates.rolling(WEEK).sum().shift() * BP,
            "basis": (market.mark / market.spot - 1).shift() * BP,
        }
    )


def margin_distance(entry, high, cash_per_unit, leverage=1):
    """Distance as fraction of the mark where equity would equal maintenance."""
    level = (entry * (1 + 1 / leverage) + cash_per_unit) / (1 + MAINT)
    return 1 - high / level if level > 0 else -1.0


def replay(market, signals, rule, perp_bp):
    if rule not in RULES:
        raise ValueError(rule)
    base = Costs(11, perp_bp + 1)
    maker = Costs(2, 2)
    stress = Costs(13, perp_bp + 3)
    n = len(market)
    spot, perp, high, rate, payment = (
        market[["spot", "perp", "high", "rate", "payment"]].to_numpy().T
    )
    last, bps8, day, week, basis = signals[["rate", "bps8", "day", "week", "basis"]].to_numpy().T
    pnl = np.zeros(n)
    trades = []
    position = None
    for i in range(1, n):
        decision = np.isfinite(last[i])
        if position is None:
            if rule == "passive":
                enter = i == 1
            elif rule == "threshold":
                enter = decision and bps8[i] >= 3
            else:
                enter = decision and last[i] > 0 and week[i] >= 2 * (base.spot + base.perp) + 15
            if not enter or i + WEEK >= n:
                continue
            position = i
            qty = BUDGET / max(spot[i], perp[i])
            cash = 0.0
            settlements = 0
            worst = worst2 = 1.0
            guard = False
            pnl[i] -= base.charge(qty, spot[i], perp[i])
        start = position
        reason = None
        if i > start:
            # Mark to the current open before this hour's funding or high is visible.
            pnl[i] += qty * ((spot[i] - spot[i - 1]) - (perp[i] - perp[i - 1]))
            if guard:
                reason = "margin"
            elif i == n - 1:
                reason = "end"
            elif rule != "passive" and i - start >= WEEK:
                reason = "timeout"
            elif decision and rule == "persistence" and day[i] <= 0:
                reason = "reversal"
            elif decision and rule == "threshold":
                if last[i] <= 0:
                    reason = "reversal"
                elif basis[i] <= 2:
                    reason = "convergence"
        # At exact settlement hours exits that were already scheduled use the
        # opening print, before funding, under the study's strict boundary rule.
        if reason:
            pnl[i] -= base.charge(qty, spot[i], perp[i])
            spot_gain = qty * (spot[i] - spot[start])
            short_gain = qty * (perp[start] - perp[i])
            gross = spot_gain + short_gain + qty * cash
            costs = [
                c.charge(qty, spot[i] + spot[start], perp[i] + perp[start])
                for c in (base, maker, stress)
            ]
            trades.append(
                {
                    "entry": market.index[start],
                    "exit": market.index[i],
                    "hours": i - start,
                    "reason": reason,
                    "quantity": qty,
                    "spot_entry": spot[start],
                    "spot_exit": spot[i],
                    "perp_entry": perp[start],
                    "perp_exit": perp[i],
                    "prior_week_bp": week[start],
                    "settlements": settlements,
                    "funding": qty * cash,
                    "spot_gain": spot_gain,
                    "short_gain": short_gain,
                    "basis_gain": spot_gain + short_gain,
                    "cost": costs[0],
                    "net": gross - costs[0],
                    "maker_net": gross - costs[1],
                    "stress_net": gross - costs[2],
                    "min_distance": worst,
                    "min_distance_2x": worst2,
                    "allocated": qty * (spot[start] + perp[start]),
                }
            )
            position = None
            continue
        if i > start and np.isfinite(rate[i]):
            cash += payment[i]
            pnl[i] += qty * payment[i]
            settlements += 1
        worst = min(worst, margin_distance(perp[start], high[i], cash))
        worst2 = min(worst2, margin_distance(perp[start], high[i], cash, 2))
        guard = worst <= 0.35
    if position is not None or not np.isclose(sum(t["net"] for t in trades), pnl.sum(), atol=1e-7):
        raise ValueError("Unreconciled position")
    return trades, pnl
