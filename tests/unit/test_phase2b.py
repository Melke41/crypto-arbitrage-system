import numpy as np
import pandas as pd
import pytest

pytest.importorskip("statsmodels")

from scripts.phase2b import N, choose, fit_blocks, half_life, metrics, simulate


def test_disjoint_selection():
    f = pd.DataFrame(
        {
            "a": ["A", "A", "C", "E"],
            "b": ["B", "C", "D", "F"],
            "p": [0.01, 0.04, 0.05, 0.001],
            "ok": [True, True, True, False],
        }
    )
    assert choose(f, "ok").tolist() == [True, False, True, False]


def test_half_life():
    assert half_life(0.5 ** np.arange(20)) == pytest.approx(1)
    assert half_life(1.05 ** np.arange(20)) == np.inf


def test_execution_and_reconciliation():
    z = np.array([0, 2.4, 2.6, 0, 0])
    opens = np.array([[50, 50], [40, 40], [100, 100], [104, 100], [90, 100]])
    rows, delta = simulate(z, opens, 1.0)
    assert rows[0]["start"] == 2 and rows[0]["end"] == 4
    assert rows[0]["gross"] == 50
    assert rows[0]["net_10bp"] == pytest.approx(48.05)
    assert delta.tolist() == pytest.approx([0, 0, -1, -20, 69.05])
    assert metrics(rows, np.pad(delta, (0, 67)))["wins"] == 1


def test_stop_cannot_reenter_without_reset():
    z = np.array([0.0, 2.3, 4.8, 1.9, 2.4, 0, 2.4, 0, 0])
    rows, _ = simulate(z, np.ones((len(z), 2)), 1.0)
    assert [r["start"] for r in rows] == [2, 7]
    assert [r["reason"] for r in rows] == ["stop", "target"]


def test_timeout():
    z = np.full(200, 2.5)
    z[0] = 0
    rows, _ = simulate(z, np.ones((200, 2)), 1.0)
    assert len(rows) == 1 and rows[0]["hours"] == 168 and rows[0]["reason"] == "timeout"


def test_holdout_never_changes_selection():
    rng = np.random.default_rng(42)
    logs = pd.DataFrame(rng.normal(size=(4 * N, 3)).cumsum(axis=0), columns=list("ABC"))
    frozen = fit_blocks(logs)
    logs.iloc[3 * N :] = 0.0
    pd.testing.assert_frame_equal(frozen, fit_blocks(logs))
    assert len(frozen) == 9 and (frozen.q >= frozen.p).all()
    assert frozen.last_training_bar.max() == 3 * N - 1
