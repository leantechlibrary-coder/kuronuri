"""試しビルドを使ってみての直し（2026-12-21）の画面のテスト（offscreen）。"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPointF, QSettings
from PyQt6.QtWidgets import QToolBar

from kuronuri.core.plan import AUTO, MANUAL, Box, PagePlan
from kuronuri.ui.main_window import ALL_CASES, AUTO_DOC, ORDER_KEY, MainWindow
from kuronuri.ui.page_view import MIN_SIZE, MODE_BLACK, MODE_KEEP, edge_hit, moved_rect, shade_path


@pytest.fixture
def settings(tmp_path):
    return QSettings(str(tmp_path / "kuronuri.ini"), QSettings.Format.IniFormat)


def _win(qtbot, settings):
    win = MainWindow(use_ocr=False, settings=settings)
    qtbot.addWidget(win)
    return win


def _loaded(qtbot, settings, pdf):
    win = _win(qtbot, settings)
    win.load(pdf)
    qtbot.waitUntil(lambda: win.analysis is not None and win._thread is None, timeout=10000)
    return win


# --- 重なった白抜き ---

def test_overlapping_keeps_are_not_shaded():
    plan = PagePlan(0, 200, 200, keeps=[Box((10, 10, 100, 100), MANUAL), Box((50, 50, 150, 150), MANUAL)])
    path = shade_path(plan)
    assert not path.contains(QPointF(75, 75))  # 重なった所も白
    assert not path.contains(QPointF(20, 20)) and not path.contains(QPointF(140, 140))
    assert path.contains(QPointF(190, 10))  # 白抜きの外は黒


def test_three_overlapping_keeps_are_not_shaded():
    plan = PagePlan(0, 200, 200, keeps=[Box((10, 10, 100, 100), MANUAL)] * 3)
    assert not shade_path(plan).contains(QPointF(50, 50))


# --- 枠の幅を変える ---

def test_edge_hit_finds_edges_and_corners():
    b = Box((10, 10, 100, 50), MANUAL)
    assert edge_hit(([b],), 10, 30, 3) == (b, "l")
    assert edge_hit(([b],), 99, 30, 3) == (b, "r")
    assert edge_hit(([b],), 50, 11, 3) == (b, "t")
    assert edge_hit(([b],), 50, 49, 3) == (b, "b")
    assert edge_hit(([b],), 100, 50, 3) == (b, "rb")
    assert edge_hit(([b],), 50, 30, 3) is None  # 真ん中はつかまない
    assert edge_hit(([b],), 200, 30, 3) is None


def test_edge_hit_inside_small_box_is_limited():
    # 高さ12の黒塗りの真ん中を押しても、辺をつかまない（内側は高さの4分の1まで）
    b = Box((150, 401, 200, 413), AUTO)
    assert edge_hit(([b],), 175, 407, 6.6) is None
    assert edge_hit(([b],), 175, 401.5, 6.6) == (b, "t")
    assert edge_hit(([b],), 175, 396, 6.6) == (b, "t")  # 外側は広くつかめる


def test_edge_hit_prefers_first_group_then_smaller():
    keep = Box((0, 0, 100, 100), MANUAL)
    small = Box((0, 40, 30, 60), MANUAL)
    black = Box((0, 0, 50, 50), AUTO)
    assert edge_hit(([black], [keep, small]), 0, 45, 3)[0] is black
    assert edge_hit(([], [keep, small]), 0, 55, 3)[0] is small


def test_moved_rect_moves_by_delta_and_keeps_min_size_and_page():
    r = (10, 10, 100, 50)
    assert moved_rect(r, "r", 50, 0, 200, 200) == (10, 10, 150, 50)
    assert moved_rect(r, "l", 300, 0, 200, 200) == (100 - MIN_SIZE, 10, 100, 50)
    assert moved_rect(r, "t", 0, -20, 200, 200) == (10, 0, 100, 50)
    assert moved_rect(r, "rb", 500, 500, 200, 200) == (10, 10, 200, 200)
    assert moved_rect(r, "t", 0, 1, 200, 200) == (10, 11, 100, 50)  # 押した所へ飛ばない


def test_resizing_auto_box_makes_it_manual_and_survives_reselect(qtbot, settings, loan_pdf):
    win = _loaded(qtbot, settings, loan_pdf)
    plan = win.analysis.plans[0]
    box = next(b for b in plan.keeps if b.source == AUTO)
    x0, y0, x1, y1 = box.rect
    win.view.resize_box(box, "r", 40, 0)
    assert box.source == MANUAL and box.rect[2] == pytest.approx(min(x1 + 40, plan.width))
    win.reselect()
    plan = win.analysis.plans[0]
    assert any(b is box for b in plan.keeps)


def test_auto_black_can_grow_but_not_shrink(qtbot, settings, loan_pdf):
    win = _loaded(qtbot, settings, loan_pdf)
    plan = win.analysis.plans[0]
    box = next(b for b in plan.blacks if b.source == AUTO and b.reason == "氏名")
    orig = box.rect
    win.view.resize_box(box, "t", 0, 5)  # 狭めようとしても
    assert box.rect == orig and box.source == MANUAL
    win.view.resize_box(box, "r", 10, 0)
    assert box.rect[2] == pytest.approx(min(orig[2] + 10, plan.width)) and box.rect[:2] == orig[:2]
    # 手の四角になってから、もう一度狭めようとしても元より狭くならない
    win.view.resize_box(box, "r", -60, 0)
    assert box.rect[2] == pytest.approx(orig[2]) and box.rect[0] == orig[0]
    win.view.resize_box(box, "l", 60, 0)
    assert box.rect[0] == pytest.approx(orig[0])
    # 選び直すと自動の黒塗りもまたできる（広げた手の黒塗りは残る）
    win.reselect()
    plan = win.analysis.plans[0]
    assert any(b.source == AUTO and b.rect == orig for b in plan.blacks)
    assert any(b is box for b in plan.blacks)


def _drag(v, a, b, jiggle=False):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    start, end = v.mapFromScene(a), v.mapFromScene(b)
    QTest.mousePress(v.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(v.viewport(), end)
    QTest.mouseRelease(v.viewport(), Qt.MouseButton.LeftButton, pos=end)


def test_two_drags_cannot_shrink_auto_black(qtbot, settings, loan_pdf):
    win = _loaded(qtbot, settings, loan_pdf)
    win.show()
    qtbot.waitExposed(win)
    win.act_black.trigger()
    plan = win.analysis.plans[0]
    box = next(b for b in plan.blacks if b.reason == "氏名")
    orig = box.rect
    x0, y0, x1, y1 = orig
    ym = (y0 + y1) / 2
    _drag(win.view, QPointF(x1, ym), QPointF(x1 + 10, ym))  # 広げる
    r = box.rect
    _drag(win.view, QPointF(r[2], ym), QPointF(x0 + 5, ym))  # 狭める
    assert box.rect[0] <= orig[0] and box.rect[2] >= orig[2] - 0.01


def test_click_with_small_jiggle_on_name_black_changes_nothing(qtbot, settings, loan_pdf):
    win = _loaded(qtbot, settings, loan_pdf)
    win.show()
    qtbot.waitExposed(win)
    win.act_black.trigger()
    plan = win.analysis.plans[0]
    box = next(b for b in plan.blacks if b.reason == "氏名")
    before = (box.rect, box.source)
    x0, y0, x1, y1 = box.rect
    for y in (y0 + 0.5, (y0 + y1) / 2):  # 辺の上でも真ん中でも
        _drag(win.view, QPointF((x0 + x1) / 2, y), QPointF((x0 + x1) / 2, y + 0.5))
    assert (box.rect, box.source) == before


def test_black_mode_drag_inside_keep_draws_black(qtbot, settings, loan_pdf):
    win = _loaded(qtbot, settings, loan_pdf)
    win.show()
    qtbot.waitExposed(win)
    plan = win.analysis.plans[0]
    win.view.add_box((100, 500, 400, 512), MODE_KEEP)
    keep = plan.keeps[-1]
    win.act_black.trigger()
    n = len(plan.blacks)
    _drag(win.view, QPointF(200, 501), QPointF(260, 560))
    assert keep.rect == (100, 500, 400, 512)
    assert len(plan.blacks) == n + 1


def test_resized_keep_and_black_are_used_in_export(qtbot, settings, loan_pdf, tmp_path):
    import numpy as np
    import pymupdf

    win = _loaded(qtbot, settings, loan_pdf)
    plan = win.analysis.plans[0]
    win.view.add_box((100, 600, 300, 700), MODE_KEEP)
    keep = plan.keeps[-1]
    win.view.resize_box(keep, "r", -100, 0)  # 200 まで狭める
    out = tmp_path / "o.pdf"
    assert win.export_to(out, quiet=True)
    d = pymupdf.open(str(out))
    pix = d[0].get_pixmap(dpi=72)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
    d.close()
    assert img[650, 150].max() > 200  # 残した所は白い紙
    assert img[650, 250].max() == 0  # 狭めて外れた所は黒


def test_drag_on_edge_resizes_instead_of_drawing(qtbot, settings, loan_pdf):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    win = _loaded(qtbot, settings, loan_pdf)
    win.show()
    qtbot.waitExposed(win)
    plan = win.analysis.plans[0]
    win.view.add_box((100, 400, 300, 450), MODE_KEEP)
    box = plan.keeps[-1]
    n = len(plan.keeps)
    v = win.view
    start = v.mapFromScene(QPointF(300, 425))
    end = v.mapFromScene(QPointF(400, 425))
    QTest.mousePress(v.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(v.viewport(), end)
    QTest.mouseRelease(v.viewport(), Qt.MouseButton.LeftButton, pos=end)
    assert len(plan.keeps) == n  # 新しい四角はできない
    assert box.rect[2] == pytest.approx(400, abs=3)


# --- 拡大 ---

def test_zoom_in_out_and_fit(qtbot, settings, loan_pdf):
    win = _loaded(qtbot, settings, loan_pdf)
    v = win.view
    base = v.transform().m11()
    v.zoom_in()
    assert v.zoom > 1 and v.transform().m11() > base
    v.zoom_out()
    v.zoom_out()
    assert v.zoom == 1.0 and v.transform().m11() == pytest.approx(base)
    for _ in range(30):
        v.zoom_in()
    assert v.zoom == pytest.approx(8.0)


def test_wheel_zooms(qtbot, settings, loan_pdf):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtGui import QWheelEvent

    win = _loaded(qtbot, settings, loan_pdf)
    v = win.view
    pos = QPointF(v.viewport().width() / 2, v.viewport().height() / 2)
    ev = QWheelEvent(pos, v.mapToGlobal(pos.toPoint()).toPointF(), QPoint(0, 0), QPoint(0, 120),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    v.wheelEvent(ev)
    assert v.zoom > 1


# --- 起動時の大きさ ---

def test_window_wide_enough_for_toolbars(qtbot, settings):
    win = _win(qtbot, settings)
    bars = win.findChildren(QToolBar)
    assert len(bars) == 2  # 2段
    need = max(tb.sizeHint().width() for tb in bars)
    avail = win.screen().availableGeometry().width()
    assert win.width() >= min(need, avail)


def test_app_font_is_enlarged(qtbot):
    from PyQt6.QtWidgets import QApplication

    from kuronuri.app import BASE_FONT_PT, _enlarge_font

    app = QApplication.instance()
    old = app.font()
    try:
        _enlarge_font(app)
        assert app.font().pointSizeF() >= BASE_FONT_PT
    finally:
        app.setFont(old)


# --- 事件類型の大分類 ---

def _items(box):
    return [box.itemText(i) for i in range(box.count())]


def test_case_box_has_all_and_five_categories(qtbot, settings):
    win = _win(qtbot, settings)
    assert _items(win.case_box) == [ALL_CASES, "金銭・契約", "不動産", "交通事故", "家事", "労働"]
    assert win.doc_box.count() == 1 + len(win.catalog.doc_types)


def test_category_narrows_doc_list(qtbot, settings):
    win = _win(qtbot, settings)
    win.case_box.setCurrentIndex(win.case_box.findData("g_kaji"))
    win._case_changed()
    ids = [win.doc_box.itemData(i) for i in range(1, win.doc_box.count())]
    assert ids == list(win.catalog.docs_for("g_kaji"))
    assert win.doc_box.itemText(0) == AUTO_DOC


def test_chosen_doc_resets_to_auto_when_not_in_category(qtbot, settings):
    win = _win(qtbot, settings)
    win.doc_box.setCurrentIndex(win.doc_box.findData("kinsen_shohi"))
    win.case_box.setCurrentIndex(win.case_box.findData("g_kaji"))
    win._case_changed()
    assert win.doc_box.currentData() is None


def test_category_change_reselects_open_file(qtbot, settings, loan_pdf):
    win = _loaded(qtbot, settings, loan_pdf)
    win.view.add_box((60, 500, 200, 520), MODE_KEEP)
    plan_before = win.analysis.plans[0]
    win.case_box.setCurrentIndex(win.case_box.findData("g_kinsen"))
    win._case_changed()
    assert win.analysis.doc_type.id == "kinsen_shohi"
    assert any(b.source == MANUAL for b in win.analysis.plans[0].keeps)
    assert win.analysis.plans[0] is plan_before


def test_category_order_is_saved_and_used_next_time(qtbot, settings):
    win = _win(qtbot, settings)
    win.set_category_order(["g_rodo", "g_kaji", "g_kinsen", "g_fudosan", "g_kotsujiko"])
    assert _items(win.case_box) == [ALL_CASES, "労働", "家事", "金銭・契約", "不動産", "交通事故"]
    win2 = _win(qtbot, settings)
    assert _items(win2.case_box)[1:3] == ["労働", "家事"]


def test_broken_order_setting_falls_back(qtbot, settings):
    settings.setValue(ORDER_KEY, ["nai", "g_kaji"])
    win = _win(qtbot, settings)
    assert _items(win.case_box) == [ALL_CASES, "家事", "金銭・契約", "不動産", "交通事故", "労働"]


def test_order_dialog_moves_items(qtbot, settings):
    from kuronuri.ui.main_window import OrderDialog, ordered_categories

    win = _win(qtbot, settings)
    dlg = OrderDialog(ordered_categories(win.catalog, []), win)
    qtbot.addWidget(dlg)
    dlg.list.setCurrentRow(4)
    dlg.shift(-1)
    dlg.shift(-1)
    assert dlg.order()[2] == "g_rodo"
    dlg.list.setCurrentRow(0)
    dlg.shift(-1)  # いちばん上より上には行かない
    assert dlg.order()[0] == "g_kinsen"


def test_ordered_categories_handles_odd_settings():
    from kuronuri.core import doctypes
    from kuronuri.ui.main_window import ordered_categories

    cat = doctypes.load()
    names = lambda gs: [g.name for g in gs]  # noqa: E731
    assert names(ordered_categories(cat, "g_kaji"))[0] == "家事"  # 1つだけだと文字列で返ることがある
    assert names(ordered_categories(cat, ["g_kaji", "g_kaji"])).count("家事") == 1
    assert names(ordered_categories(cat, None)) == [g.name for g in cat.categories]
    assert names(ordered_categories(cat, 3)) == [g.name for g in cat.categories]
