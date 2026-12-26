"""Offline equal-unit linear perpetual hedge on two isolated venues."""

import numpy as np

WEEK = 168
HURDLE = 40.0
METHODS = ("strict", "top6", "scaled")
FEES = np.array([6.0, 6.5]) / 10000


def select(gaps, method):
    if method not in METHODS:
        raise ValueError(method)
    ordered = sorted(gaps, key=lambda a: (-abs(gaps[a]), a))
    routes = []
    for a in ordered[:6]:
        gap = gaps[a]
        if not gap or (method == "strict" and abs(gap) < HURDLE):
            continue
        weight = min(1, abs(gap) / HURDLE) if method == "scaled" else 1.0
        routes.append((a, gap, weight))
    return routes


def distance(entry, adverse, side, cash, leverage):
    """Margin buffer in units of initial notional, adjusted by maintenance."""
    # Solve initial margin + unrealized P&L + funding = .5% of mark notional.
    liquidation = (entry * (side - 1 / leverage) - cash) / (side - 0.005)
    # Long at 1x can have a zero or negative liquidation level. Use entry as
    # distance scale on longs, liquidation level on shorts.
    scale = np.where(side > 0, entry, liquidation)
    return side * (adverse - liquidation) / scale


def position(bars, gap, limit):
    """Arrays ordered Binance then Bybit. Funding payments are signed per long."""
    px = bars["price"]
    if len(px) < 2 or not np.isfinite(px).all() or not np.isfinite(bars["adverse"]).all():
        raise ValueError("Cannot price an active hedge")
    sides = np.array([-1.0, 1.0]) * np.sign(gap)
    q = limit / max(px[0])
    adverse = np.where(sides > 0, bars["adverse"][:, :, 0], bars["adverse"][:, :, 1])
    signed = bars["funding"] * (-sides)
    signed[0] = 0.0
    cash = signed.cumsum(axis=0)
    guard = distance(px[0], adverse, sides, cash, 1)
    warnings = np.flatnonzero(guard.min(axis=1) <= 0.35)
    last = min(len(px) - 1, int(warnings[0]) + 1) if len(warnings) else len(px) - 1
    d2 = distance(px[0], adverse[:last], sides, cash[:last], 2)
    gain = q * (px[last] - px[0]) * sides
    income = q * cash[last - 1]
    volume = q * (px[0] + px[last])
    net = gain + income - volume * FEES
    marks = np.zeros((len(px), 2))
    marks[0] -= q * px[0] * FEES
    marks[1 : last + 1] += q * np.diff(px[: last + 1], axis=0) * sides
    marks[1:last] += q * signed[1:last]
    marks[last] -= q * px[last] * FEES
    np.testing.assert_allclose(marks.sum(axis=0), net, atol=1e-8)
    return {
        "hours": last,
        "reason": "guard" if len(warnings) and warnings[0] < last else "scheduled",
        "qty": q,
        "binance_funding": income[0],
        "bybit_funding": income[1],
        "funding": income.sum(),
        "basis": gain.sum(),
        "cost": volume @ FEES,
        "net": net.sum(),
        "binance_net": net[0],
        "bybit_net": net[1],
        "stress": net.sum() - 0.0002 * volume.sum(),
        "maker": net.sum() + 0.0004 * volume[0],
        "distance_1x": guard[:last].min(),
        "distance_2x": d2.min(),
        "entry_binance": px[0, 0],
        "entry_bybit": px[0, 1],
        "exit_binance": px[last, 0],
        "exit_bybit": px[last, 1],
    }, marks
