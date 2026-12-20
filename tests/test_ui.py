"""画面のテスト（offscreen）。"""

from __future__ import annotations

import pymupdf

from kuronuri.core.plan import MANUAL
from kuronuri.ui.main_window import MainWindow
from kuronuri.ui.page_view import MODE_BLACK, MODE_KEEP


def test_open_draw_and_export(qtbot, loan_pdf, tmp_path):
    win = MainWindow(use_ocr=False)
    qtbot.addWidget(win)
    win.load(loan_pdf)
    # 読み込みのスレッドが終わるまで待つ（終わる前は書き出しを受け付けない）
    qtbot.waitUntil(lambda: win.analysis is not None and win._thread is None, timeout=10000)
    assert win.analysis.doc_type.id == "kinsen_shohi"
    plan = win.analysis.plans[0]
    n_keep, n_black = len(plan.keeps), len(plan.blacks)
    win.view.add_box((60, 320, 300, 340), MODE_KEEP)
    win.view.add_box((60, 340, 100, 360), MODE_BLACK)
    assert len(plan.keeps) == n_keep + 1 and len(plan.blacks) == n_black + 1
    # 選び直しても手の四角は残る
    win.reselect()
    plan = win.analysis.plans[0]
    assert any(b.source == MANUAL for b in plan.keeps) and any(b.source == MANUAL for b in plan.blacks)
    # 消す
    box = next(b for b in plan.keeps if b.source == MANUAL)
    win.view.remove_box(box)
    assert not any(b.source == MANUAL for b in plan.keeps)
    out = tmp_path / "o.pdf"
    assert win.export_to(out, quiet=True)
    d = pymupdf.open(str(out))
    assert d[0].get_text().strip() == ""
    d.close()


def test_doc_type_can_be_chosen(qtbot, loan_pdf):
    win = MainWindow(use_ocr=False)
    qtbot.addWidget(win)
    win.load(loan_pdf)
    # 読み込みのスレッドが終わるまで待つ（終わる前は書き出しを受け付けない）
    qtbot.waitUntil(lambda: win.analysis is not None and win._thread is None, timeout=10000)
    win.doc_box.setCurrentIndex(win.doc_box.findData("chintai_keiyaku"))
    win.reselect()
    assert win.analysis.doc_type.id == "chintai_keiyaku"


def test_reselect_uses_body_to_tell_family_register_from_land_register(qtbot, tmp_path):
    # 戸籍も登記も表題は「全部事項証明書」。選び直しでも1ページ目の項目の当たりで戸籍のままになる
    from conftest import make_pdf

    pdf = make_pdf(tmp_path / "k.pdf", [[
        (200, 70, "全部事項証明書", 20),
        (60, 140, "戸籍事項　戸籍編製　【編製日】令和2年4月1日", 11),
        (60, 170, "婚姻　【婚姻日】令和2年4月1日", 11),
        (60, 200, "【続柄】長男", 11),
    ]])
    win = MainWindow(use_ocr=False)
    qtbot.addWidget(win)
    win.load(pdf)
    qtbot.waitUntil(lambda: win.analysis is not None and win._thread is None, timeout=10000)
    assert win.analysis.doc_type.id == "koseki"
    win.reselect()
    assert win.analysis.doc_type.id == "koseki"


def test_failed_load_keeps_previous_file(qtbot, loan_pdf, tmp_path, monkeypatch):
    from kuronuri.ui import main_window

    warnings = []
    monkeypatch.setattr(main_window.QMessageBox, "warning", lambda *a, **k: warnings.append(a))
    win = MainWindow(use_ocr=False)
    qtbot.addWidget(win)
    win.load(loan_pdf)
    qtbot.waitUntil(lambda: win.analysis is not None and win._thread is None, timeout=10000)
    first = win.analysis
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    win.load(bad)
    qtbot.waitUntil(lambda: bool(warnings) and win._thread is None, timeout=10000)
    assert win.analysis is first and win.src_pdf == loan_pdf
    assert win.export_to(tmp_path / "o.pdf", quiet=True)


def test_default_export_name_hides_source_name(tmp_path):
    from datetime import date

    from kuronuri.ui.main_window import default_export_path

    src = tmp_path / "山田_借用書.pdf"
    today = date(2026, 12, 18)
    p = default_export_path(src, today)
    assert p == tmp_path / "kuronuri_20261218_1.pdf"
    p.write_bytes(b"x")
    assert default_export_path(src, today) == tmp_path / "kuronuri_20261218_2.pdf"
