"""元に戻す・やり直し。開いているファイルごとに、白抜き・黒塗りの四角の状態を覚えておく。

覚えるのは、四角を描く・消す・幅を変える・自動で選び直す（事件類型・書類の種類・必ず隠す語を変えたときも）
の前の状態。画面（Qt）を使わないので、ファイルを複数開けるようにしたときも、ファイルごとに1つ持てばよい。
"""

from __future__ import annotations

from dataclasses import dataclass, replace

HISTORY_LIMIT = 200  # これより古い状態は捨てる


@dataclass(frozen=True)
class State:
    doc_type: object  # DocType か None
    case_id: str | None
    doc_id: str | None  # 書類の種類の欄で選んでいたもの（None は「自動で当てる」）
    must_hide: tuple[str, ...]
    pages: tuple  # ページごとの（白抜きの四角の組、黒塗りの四角の組）


def snapshot(analysis, case_id=None, doc_id=None, must_hide=()) -> State:
    pages = tuple((tuple(replace(b) for b in p.keeps), tuple(replace(b) for b in p.blacks)) for p in analysis.plans)
    return State(analysis.doc_type, case_id, doc_id, tuple(must_hide), pages)


def restore(analysis, state: State) -> None:
    """四角の状態を state に戻す（四角は写しを入れる。state はあとで何度でも使える）。"""
    analysis.doc_type = state.doc_type
    for plan, (keeps, blacks) in zip(analysis.plans, state.pages):
        plan.keeps = [replace(b) for b in keeps]
        plan.blacks = [replace(b) for b in blacks]


class History:
    def __init__(self, limit: int = HISTORY_LIMIT):
        self.limit = limit
        self._undo: list[State] = []
        self._redo: list[State] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def push(self, before: State) -> None:
        """変える前の状態を覚える。新しく変えたら、やり直しの分は消す。
        直前に覚えた状態と同じなら覚えない（同じ書類の種類を選び直しただけ、など）。"""
        if self._undo and self._undo[-1] == before:
            return
        self._undo.append(before)
        if self.limit > 0:
            del self._undo[:-self.limit]
        self._redo.clear()

    def undo(self, current: State) -> State | None:
        if not self._undo:
            return None
        self._redo.append(current)
        return self._undo.pop()

    def redo(self, current: State) -> State | None:
        if not self._redo:
            return None
        self._undo.append(current)
        return self._redo.pop()

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()


def changed_pages(a: State, b: State) -> list[int]:
    """2つの状態で四角が違うページ（の番号）。"""
    return [i for i, (x, y) in enumerate(zip(a.pages, b.pages)) if x != y]
