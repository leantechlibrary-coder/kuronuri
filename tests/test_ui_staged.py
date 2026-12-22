"""画面：1ページ目を先に見せる間の安全（offscreen）。名前・住所はすべて架空のもの。"""

from __future__ import annotations

import threading

import pytest
from conftest import LOAN_LINES, make_pdf, make_tiny_ocr

from kuronuri.core import document
from kuronuri.ui.main_window import MainWindow


class GatedOcr:
    """1ページ目はすぐ読み、2ページ目からは gate が開くまで待つOCR（読んでいる途中の画面を確かめるため）。"""

    def __init__(self):
        self.inner = make_tiny_ocr()
        self.gate = threading.Event()
        self.calls = 0

    def load(self):
        self.inner.load()

    def recognize(self, image, page_no=None):
        self.calls += 1
        if self.calls > 1:
            assert self.gate.wait(20)
        return self.inner.recognize(image, page_no)


@pytest.fixture
def scan3(tmp_path):
    return make_pdf(tmp_path / "s3.pdf", [LOAN_LINES, LOAN_LINES, LOAN_LINES], scanned=True)


def _first_shown(win):
    return win.analysis is not None and win._thread is not None


def test_first_page_is_shown_while_the_rest_is_read_and_cannot_be_exported(qtbot, scan3, tmp_path):
    eng = GatedOcr()
    win = MainWindow(ocr_engine=eng)
    qtbot.addWidget(win)
    try:
        win.load(scan3)
        qtbot.waitUntil(lambda: _first_shown(win), timeout=20000)
        a = win.analysis
        assert not document.is_complete(a.pdf)
        # まだ読んでいないページには白抜きがない（全部黒）
        assert all(p.keeps == [] for p in a.plans[1:])
        # 書き出しは受け付けない（読んでいないページが白いまま出ないように）
        out = tmp_path / "o.pdf"
        assert not win.export_to(out, quiet=True)
        assert not out.exists()
        assert not win.act_export.isEnabled()
        # 読んでいる間は四角を描けない（読み終わったら選び直すため）
        assert not win.view.editable
        # まだ読んでいないページも見られる（全部黒）
        win.go(2)
        assert win.page == 2
        assert "まだ読んでいます" in win.notes.text()
        assert "読んでいます" in win.statusBar().currentMessage()
    finally:
        eng.gate.set()
    qtbot.waitUntil(lambda: win._thread is None, timeout=30000)
    a = win.analysis
    assert document.is_complete(a.pdf)
    assert win.page == 2  # 見ていたページのまま
    # 全部のページを読み、選び直した（小さなOCRは中身を読めないので、白抜きの数ではなく読んだ印で見る）
    assert [p.source for p in a.pdf.pages] == ["ocr", "ocr", "ocr"]
    assert not any("まだ読んでいます" in n for p in a.plans for n in p.notes)
    assert "まだ読んでいます" not in win.notes.text()
    assert win.view.editable and win.act_export.isEnabled()
    assert not win.history.can_undo  # 読み終える前の状態には戻れない
    out = tmp_path / "o.pdf"
    assert win.export_to(out, quiet=True)
    assert out.exists()


def test_editing_is_blocked_while_reading(qtbot, scan3):
    eng = GatedOcr()
    win = MainWindow(ocr_engine=eng)
    qtbot.addWidget(win)
    try:
        win.load(scan3)
        qtbot.waitUntil(lambda: _first_shown(win), timeout=20000)
        plan = win.analysis.plans[0]
        n = len(plan.keeps)
        from PyQt6.QtCore import QPointF, Qt
        from PyQt6.QtGui import QMouseEvent

        def ev(kind, x, y):
            return QMouseEvent(kind, QPointF(x, y), QPointF(x, y), Qt.MouseButton.LeftButton,
                               Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)

        win.view.mousePressEvent(ev(QMouseEvent.Type.MouseButtonPress, 10, 10))
        win.view.mouseMoveEvent(ev(QMouseEvent.Type.MouseMove, 200, 200))
        win.view.mouseReleaseEvent(ev(QMouseEvent.Type.MouseButtonRelease, 200, 200))
        assert len(plan.keeps) == n
        assert not win.history.can_undo
        win.reselect()  # 押せないはずだが、呼ばれても何もしない
        assert not win.history.can_undo
    finally:
        eng.gate.set()
    qtbot.waitUntil(lambda: win._thread is None, timeout=30000)


def test_same_file_opens_without_ocr_the_second_time(qtbot, scan3):
    eng = GatedOcr()
    eng.gate.set()
    win = MainWindow(ocr_engine=eng)
    qtbot.addWidget(win)
    win.load(scan3)
    qtbot.waitUntil(lambda: win.analysis is not None and win._thread is None, timeout=30000)
    calls = eng.calls
    first_texts = [p.text for p in win.analysis.pdf.pages]
    win.load(scan3)
    qtbot.waitUntil(lambda: win._thread is None and win._load_token == 2, timeout=30000)
    qtbot.wait(50)
    assert eng.calls == calls
    assert [p.text for p in win.analysis.pdf.pages] == first_texts


def test_closing_while_reading_stops_soon(qtbot, scan3):
    eng = GatedOcr()
    win = MainWindow(ocr_engine=eng)
    qtbot.addWidget(win)
    win.load(scan3)
    qtbot.waitUntil(lambda: _first_shown(win), timeout=20000)
    win._loader.cancel()  # 閉じるときと同じ（次のページを読む前にやめる）
    eng.gate.set()  # 今読んでいるページは読み終える
    win.close()
    assert win._thread is None or win._thread.isFinished()
    assert eng.calls <= 2  # 3ページ目は読まずにやめる
