"""元に戻す・やり直し（core/history.py）。"""

from kuronuri.core.history import History, restore, snapshot
from kuronuri.core.plan import MANUAL, Box, PagePlan


class _A:
    def __init__(self):
        self.doc_type = None
        self.plans = [PagePlan(0, 100, 100)]


def test_undo_redo_round_trip():
    a, h = _A(), History()
    h.push(snapshot(a))
    a.plans[0].keeps.append(Box((1, 1, 10, 10), MANUAL))
    h.push(snapshot(a))
    a.plans[0].blacks.append(Box((2, 2, 5, 5), MANUAL))
    restore(a, h.undo(snapshot(a)))
    assert len(a.plans[0].keeps) == 1 and a.plans[0].blacks == []
    restore(a, h.undo(snapshot(a)))
    assert a.plans[0].keeps == []
    assert h.undo(snapshot(a)) is None
    restore(a, h.redo(snapshot(a)))
    restore(a, h.redo(snapshot(a)))
    assert len(a.plans[0].keeps) == 1 and len(a.plans[0].blacks) == 1
    assert h.redo(snapshot(a)) is None


def test_new_change_clears_redo():
    a, h = _A(), History()
    h.push(snapshot(a))
    a.plans[0].keeps.append(Box((1, 1, 10, 10), MANUAL))
    restore(a, h.undo(snapshot(a)))
    assert h.can_redo
    h.push(snapshot(a))
    assert not h.can_redo


def test_snapshot_is_not_changed_by_later_edits():
    a, h = _A(), History()
    a.plans[0].keeps.append(Box((1, 1, 10, 10), MANUAL))
    h.push(snapshot(a))
    a.plans[0].keeps[0].rect = (0, 0, 50, 50)  # 幅を変える（四角そのものを書き換える）
    restore(a, h.undo(snapshot(a)))
    assert a.plans[0].keeps[0].rect == (1, 1, 10, 10)


def test_limit():
    a, h = _A(), History(limit=3)
    for _ in range(10):
        h.push(snapshot(a))
    n = 0
    while h.undo(snapshot(a)) is not None:
        n += 1
    assert n == 3
