"""元に戻す・やり直し（画面）。"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPointF, QSettings

from kuronuri.core.plan import AUTO, MANUAL
from kuronuri.ui.main_window import MainWindow
from kuronuri.ui.page_view import MODE_BLACK, MODE_KEEP


@pytest.fixture
def win(qtbot, tmp_path, loan_pdf):
    w = MainWindow(use_ocr=False, settings=QSettings(str(tmp_path / "k.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(w)
    w.load(loan_pdf)
    qtbot.waitUntil(lambda: w.analysis is not None and w._thread is None, timeout=10000)
    return w


def _rects(plan):
    return [b.rect for b in plan.keeps], [b.rect for b in plan.blacks]


def test_nothing_to_undo_after_open(win):
    assert not win.act_undo.isEnabled() and not win.act_redo.isEnabled()


def test_undo_redo_add_box(win):
    plan = win.analysis.plans[0]
    before = _rects(plan)
    win.view.add_box((60, 600, 300, 650), MODE_KEEP)
    win.view.add_box((60, 660, 300, 700), MODE_BLACK)
    after = _rects(win.analysis.plans[0])
    assert win.act_undo.isEnabled()
    win.undo()
    win.undo()
    assert _rects(win.analysis.plans[0]) == before
    assert not win.act_undo.isEnabled() and win.act_redo.isEnabled()
    win.redo()
    win.redo()
    assert _rects(win.analysis.plans[0]) == after


def test_undo_remove_box(win):
    plan = win.analysis.plans[0]
    before = _rects(plan)
    win.view.remove_box(plan.keeps[0])
    assert _rects(win.analysis.plans[0]) != before
    win.undo()
    assert _rects(win.analysis.plans[0]) == before


def test_undo_resize_restores_auto_box(win):
    plan = win.analysis.plans[0]
    box = next(b for b in plan.keeps if b.source == AUTO)
    orig = box.rect
    win.view.resize_box(box, "r", 30, 0)
    win.undo()
    plan = win.analysis.plans[0]
    assert any(b.rect == orig and b.source == AUTO for b in plan.keeps)


def test_undo_mouse_resize_is_one_step_and_click_alone_records_nothing(win, qtbot):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    win.show()
    qtbot.waitExposed(win)
    v = win.view
    win.view.add_box((100, 400, 300, 450), MODE_KEEP)
    plan = win.analysis.plans[0]
    box = plan.keeps[-1]
    n_undo = len(win.history._undo)
    # 押して離しただけ（動かさない）では何も覚えない
    p = v.mapFromScene(QPointF(300, 425))
    QTest.mousePress(v.viewport(), Qt.MouseButton.LeftButton, pos=p)
    QTest.mouseRelease(v.viewport(), Qt.MouseButton.LeftButton, pos=p)
    assert len(win.history._undo) == n_undo
    # 何回も動かしても、元に戻すのは1回で元の幅
    QTest.mousePress(v.viewport(), Qt.MouseButton.LeftButton, pos=p)
    for x in (320, 340, 380):
        QTest.mouseMove(v.viewport(), v.mapFromScene(QPointF(x, 425)))
    QTest.mouseRelease(v.viewport(), Qt.MouseButton.LeftButton, pos=v.mapFromScene(QPointF(380, 425)))
    assert box.rect[2] == pytest.approx(380, abs=3)
    assert len(win.history._undo) == n_undo + 1
    win.undo()
    assert win.analysis.plans[0].keeps[-1].rect == (100, 400, 300, 450)


def test_undo_reselect_and_doc_box(win):
    plan = win.analysis.plans[0]
    before = _rects(plan)
    win.doc_box.setCurrentIndex(win.doc_box.findData("ryoshusho"))
    win.reselect()
    assert win.analysis.doc_type.id == "ryoshusho"
    win.undo()
    assert win.analysis.doc_type.id == "kinsen_shohi"
    assert win.doc_box.currentData() is None  # 欄も「自動で当てる」に戻る
    assert _rects(win.analysis.plans[0]) == before
    win.redo()
    assert win.analysis.doc_type.id == "ryoshusho" and win.doc_box.currentData() == "ryoshusho"


def test_undo_category_change(win):
    win.case_box.setCurrentIndex(win.case_box.findData("g_kaji"))
    win._case_changed()
    win.undo()
    assert win.case_box.currentData() is None


def test_new_change_clears_redo(win):
    win.view.add_box((60, 600, 300, 650), MODE_KEEP)
    win.undo()
    assert win.act_redo.isEnabled()
    win.view.add_box((60, 660, 300, 700), MODE_KEEP)
    assert not win.act_redo.isEnabled()


def test_opening_another_file_clears_history(win, qtbot, tmp_path):
    from conftest import LOAN_LINES, make_pdf

    win.view.add_box((60, 600, 300, 650), MODE_KEEP)
    assert win.act_undo.isEnabled()
    other = make_pdf(tmp_path / "other.pdf", [LOAN_LINES])
    win.load(other)
    qtbot.waitUntil(lambda: win._thread is None and win.src_name == other, timeout=10000)
    assert not win.act_undo.isEnabled() and not win.act_redo.isEnabled()


def test_shortcuts(win):
    from PyQt6.QtGui import QKeySequence

    assert win.act_undo.shortcut() == QKeySequence(QKeySequence.StandardKey.Undo)
    assert win.act_redo.shortcut().toString() == "Ctrl+Y"


def test_undo_survives_export(win, tmp_path):
    win.view.add_box((60, 600, 300, 650), MODE_KEEP)
    assert win.export_to(tmp_path / "o.pdf", quiet=True)
    win.undo()
    assert not any(b.rect == (60, 600, 300, 650) for b in win.analysis.plans[0].keeps if b.source == MANUAL)


def _two_page(qtbot, tmp_path):
    from conftest import LOAN_LINES, make_pdf

    w = MainWindow(use_ocr=False, settings=QSettings(str(tmp_path / "k2.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(w)
    w.load(make_pdf(tmp_path / "two.pdf", [LOAN_LINES, LOAN_LINES]))
    qtbot.waitUntil(lambda: w.analysis is not None and w._thread is None, timeout=10000)
    return w


def test_undo_on_other_page_shows_that_page(qtbot, tmp_path):
    w = _two_page(qtbot, tmp_path)
    w.go(1)
    w.view.add_box((60, 600, 300, 650), MODE_BLACK)
    w.go(0)
    w.undo()
    assert w.page == 1  # 見えないページで黒塗りが消えないよう、そのページを見せる
    assert "2ページ目" in w.statusBar().currentMessage()


def test_undo_on_same_page_keeps_zoom(win):
    win.view.zoom_in()
    win.view.zoom_in()
    z = win.view.zoom
    win.view.add_box((60, 600, 300, 650), MODE_KEEP)
    win.undo()
    assert win.view.zoom == z
    assert "元に戻しました" in win.statusBar().currentMessage()


def test_same_reselect_twice_records_once(win):
    win.view.add_box((60, 600, 300, 650), MODE_KEEP)
    win.undo()
    assert win.act_redo.isEnabled()
    win.reselect()  # 何も変わらない選び直し
    assert win.act_redo.isEnabled()  # やり直しの分は消えない


def test_undo_must_hide_is_announced(win, monkeypatch):
    from PyQt6.QtWidgets import QInputDialog

    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a, **k: ("汐見", True))
    win.edit_must_hide()
    assert win.must_hide == ["汐見"]
    win.undo()
    assert win.must_hide == []
    assert "必ず隠す語も元に戻しました" in win.statusBar().currentMessage()
