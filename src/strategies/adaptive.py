"""Causal, hourly paired-spread forecasts for offline evaluation."""

from dataclasses import dataclass

import numpy as np

WINDOW = 720


@dataclass(frozen=True)
class Forecast:
    beta: float
    center: float
    scale: float
    z: float
    timing: bool = True
    regime: bool = True
    half_life: float = np.nan
    decay_hours: float = np.nan
    edge_bp: float = np.nan


def ou(history):
    """Map an hourly AR(1) with intercept to the exact discrete OU transition."""
    lag, lead = history[:-1], history[1:]
    x = lag - lag.mean()
    if x @ x <= 1e-16:
        return None
    phi = float(x @ (lead - lead.mean()) / (x @ x))
    if not 0 < phi < 1:
        return None
    intercept = lead.mean() - phi * lag.mean()
    error = lead - intercept - phi * lag
    stationary = np.sqrt((error @ error) / (len(x) - 2) / (1 - phi * phi))
    if stationary <= 1e-10:
        return None
    return intercept / (1 - phi), stationary, -np.log(phi)


def stable(prices, beta):
    returns = np.diff(prices, axis=0)
    residual = returns[:, 0] - beta * returns[:, 1]
    recent = returns[-72:]
    if np.std(residual[-24:]) > 2 * np.std(residual) or min(recent.std(axis=0)) < 1e-12:
        return False
    return bool(np.corrcoef(recent.T)[0, 1] >= 0.30)


def forecasts(logs):
    """First 60 days initialize state. Next 30 provide trailing innovations."""
    a, b = logs.T
    initial = 2 * WINDOW
    if len(a) <= 3 * WINDOW or not np.isfinite(logs).all():
        raise ValueError("Need 90 days of hourly training and a test period")
    anchor = b[:initial].mean()
    x = b - anchor
    if x[:initial] @ x[:initial] < 1e-12:
        raise ValueError("Unidentifiable hedge")
    state = np.array(
        [a[:initial].mean(), (x[:initial] @ a[:initial]) / (x[:initial] @ x[:initial])]
    )
    noise = np.var(a[:initial] - state[0] - state[1] * x[:initial], ddof=2)
    if noise <= 1e-14:
        raise ValueError("Degenerate initial fit")
    cov = np.diag([noise, 0.01])
    process = np.diag([noise * 1e-4, 1e-6])
    errors = np.empty(len(a))
    out = {"kalman": [], "ou": []}
    for i in range(initial, len(a)):
        prior = cov + process
        h = np.array([1.0, x[i]])
        errors[i] = a[i] - h @ state
        if i >= 3 * WINDOW:
            history = errors[i - WINDOW : i]
            beta = float(state[1])
            center = state[0] - beta * anchor
            mean = history.mean()
            scale = max(history.std(ddof=1), 1e-10)
            baseline = Forecast(beta, center + mean, scale, (errors[i] - mean) / scale)
            out["kalman"].append(baseline)
            model = ou(history)
            if model is None:
                out["ou"].append(Forecast(beta, center + mean, scale, np.nan, False, False))
            else:
                mu, sigma, kappa = model
                z = (errors[i] - mu) / sigma
                half = np.log(2) / kappa
                decay = np.log(max(1, abs(z) / 0.4)) / kappa
                edge = (abs(z) - 0.4) * sigma * 10000 / (1 + abs(beta)) - 20
                allowed = bool(2 <= half <= 72 and decay <= 168 and edge >= 15)
                calm = stable(logs[i - WINDOW : i + 1], beta)
                out["ou"].append(
                    Forecast(beta, center + mu, sigma, z, allowed, calm, half, decay, edge)
                )
        # Only the next decision can use this observation's posterior.
        gain = prior @ h / (h @ prior @ h + noise)
        state = state + gain * errors[i]
        transform = np.eye(2) - np.outer(gain, h)
        cov = transform @ prior @ transform.T + noise * np.outer(gain, gain)
    return out
