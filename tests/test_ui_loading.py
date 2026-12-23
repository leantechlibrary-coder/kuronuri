"""画面：読み込み中の進み具合・同じファイル・閉じるとき・失敗したとき（offscreen）。名前・住所はすべて架空のもの。"""

from __future__ import annotations

import threading

import pytest
from conftest import LOAN_LINES, make_pdf, make_tiny_ocr

from kuronuri.ui.main_window import MainWindow


class GatedOcr:
    """1ページ目はすぐ読み、2ページ目からは gate が開くまで待つOCR。fail_on：その回で OcrResultError を出す。"""

    def __init__(self, fail_on: int | None = None):
        self.inner = make_tiny_ocr()
        self.gate = threading.Event()
        self.calls = 0
        self.fail_on = fail_on

    def load(self):
        self.inner.load()

    def recognize(self, image, page_no=None):
        self.calls += 1
        if self.calls > 1:
            assert self.gate.wait(20)
        if self.calls == self.fail_on:
            from kuronuri.core.ocr_engine import OcrResultError

            raise OcrResultError("架空の失敗")
        return self.inner.recognize(image, page_no)


@pytest.fixture
def scan3(tmp_path):
    return make_pdf(tmp_path / "s3.pdf", [LOAN_LINES, LOAN_LINES, LOAN_LINES], scanned=True)


def test_nothing_is_shown_until_every_page_is_read(qtbot, scan3, tmp_path):
    """読み終わるまで、進み具合だけを出す。読み終わったらすぐ描ける・書き出せる。"""
    eng = GatedOcr()
    win = MainWindow(ocr_engine=eng)
    qtbot.addWidget(win)
    try:
        win.load(scan3)
        qtbot.waitUntil(lambda: eng.calls >= 2, timeout=20000)
        assert win.analysis is None
        assert not win.act_export.isEnabled() and not win.export_to(tmp_path / "o.pdf", quiet=True)
    finally:
        eng.gate.set()
    qtbot.waitUntil(lambda: win.analysis is not None and win._thread is None, timeout=30000)
    assert [p.source for p in win.analysis.pdf.pages] == ["ocr", "ocr", "ocr"]
    assert win.view.editable and win.act_export.isEnabled()
    out = tmp_path / "o.pdf"
    assert win.export_to(out, quiet=True) and out.exists()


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


def test_closing_while_reading_stops_soon(qtbot, scan3, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a))
    eng = GatedOcr()
    win = MainWindow(ocr_engine=eng)
    qtbot.addWidget(win)
    win.load(scan3)
    qtbot.waitUntil(lambda: eng.calls >= 2, timeout=20000)
    threading.Timer(0.3, eng.gate.set).start()  # 閉じたあとで、今読んでいるページを読み終えさせる
    win.close()  # 閉じる側がやめる合図を出してから待つ
    assert win._thread is None or win._thread.isFinished()
    assert eng.calls <= 2  # 3ページ目は読まずにやめる
    qtbot.wait(100)
    assert warned == []  # やめたことは知らせない（閉じたのは利用者）


def test_ocr_failure_message_is_shown(qtbot, scan3, monkeypatch):
    """OCRが失敗したら、その文をそのまま知らせ、ファイルは開かない。"""
    from PyQt6.QtWidgets import QMessageBox

    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[2] if len(a) > 2 else a))
    eng = GatedOcr(fail_on=2)
    eng.gate.set()
    win = MainWindow(ocr_engine=eng)
    qtbot.addWidget(win)
    win.load(scan3)
    qtbot.waitUntil(lambda: win._thread is None and eng.calls >= 2, timeout=30000)
    qtbot.wait(50)
    assert win.analysis is None
    assert warned and "架空の失敗" in str(warned[0])
    assert "読んでいます" not in win.statusBar().currentMessage()  # 進み具合を残さない


def test_closing_removes_the_work_folder_of_the_file_being_read(qtbot, scan3):
    """読んでいる途中で閉じたら、読んでいたファイルの一時フォルダ（WordならPDFにしたもの）を残さない。"""
    eng = GatedOcr()
    win = MainWindow(ocr_engine=eng)
    qtbot.addWidget(win)
    win.load(scan3)
    qtbot.waitUntil(lambda: eng.calls >= 2, timeout=20000)
    work_dir = win._loader.work_dir
    assert work_dir.exists()
    threading.Timer(0.3, eng.gate.set).start()
    win.close()
    assert not work_dir.exists()
    qtbot.wait(100)
    assert win.analysis is None  # 閉じたあとに届いた結果は使わない


def test_progress_is_shown_in_the_status_bar_for_every_file(qtbot, scan3, tmp_path):
    """読んでいる間は、下の欄にも「読んでいます（2/3ページ）」を出す（2つ目のファイルでも）。"""
    other = make_pdf(tmp_path / "other.pdf", [LOAN_LINES[:5]] * 3, scanned=True)
    win = MainWindow(ocr_engine=GatedOcr())
    qtbot.addWidget(win)
    for f in (scan3, other):
        eng = GatedOcr()
        win.ocr_engine = eng
        win.load(f)
        qtbot.waitUntil(lambda: eng.calls >= 2, timeout=20000)
        qtbot.waitUntil(lambda: "読んでいます（2/3ページ）" in win.statusBar().currentMessage(), timeout=5000)
        eng.gate.set()
        qtbot.waitUntil(lambda: win._thread is None, timeout=30000)


def test_reopened_file_says_it_was_not_read_again(qtbot, scan3):
    """同じファイルを開き直すと、覚えた結果ですぐ開く（進み具合は出ない）ので、そう知らせる。"""
    eng = GatedOcr()
    eng.gate.set()
    win = MainWindow(ocr_engine=eng)
    qtbot.addWidget(win)
    win.load(scan3)
    qtbot.waitUntil(lambda: win.analysis is not None and win._thread is None, timeout=30000)
    assert "読み直さず" not in win.statusBar().currentMessage()
    win.load(scan3)
    qtbot.waitUntil(lambda: win._thread is None and win._load_token == 2, timeout=30000)
    qtbot.waitUntil(lambda: "読み直さず" in win.statusBar().currentMessage(), timeout=5000)
