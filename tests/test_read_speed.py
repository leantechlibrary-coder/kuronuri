"""読み込みを速くする2点（起動したらすぐ準備／同じファイルは読み直さない）と、途中でやめること。
名前・住所はすべて架空のもの。"""

from __future__ import annotations

import threading

import pytest
from conftest import LOAN_LINES, make_pdf, make_tiny_ocr

from kuronuri.core import document, namesplit, warmup
from kuronuri.core.pdf_text import PdfError


class CountingOcr:
    """本物と同じ入出力の小さなOCRで、呼ばれた回数を数える。"""

    def __init__(self):
        self.inner = make_tiny_ocr()
        self.calls = 0

    def recognize(self, image, page_no=None):
        self.calls += 1
        return self.inner.recognize(image, page_no)


@pytest.fixture
def scan3(tmp_path):
    return make_pdf(tmp_path / "s3.pdf", [LOAN_LINES, LOAN_LINES, LOAN_LINES], scanned=True)


def test_reads_every_page(scan3):
    seen = []
    pdf = document.read_document(scan3, CountingOcr(), progress=lambda i, n: seen.append((i, n)))
    assert [p.source for p in pdf.pages] == ["ocr", "ocr", "ocr"]
    assert seen == [(0, 3), (1, 3), (2, 3), (3, 3)]


def test_same_file_is_not_read_again(scan3):
    cache = document.OcrCache()
    eng = CountingOcr()
    full = document.read_document(scan3, eng, cache=cache)
    assert eng.calls == 3
    again = document.read_document(scan3, eng, cache=cache)
    assert eng.calls == 3  # OCRを呼ばない
    assert [p.text for p in again.pages] == [p.text for p in full.pages]


def test_changed_file_is_read_again(scan3, tmp_path):
    cache = document.OcrCache()
    eng = CountingOcr()
    document.read_document(scan3, eng, cache=cache)
    other = make_pdf(tmp_path / "s3.pdf", [LOAN_LINES, LOAN_LINES], scanned=True)  # 同じ名前で中身が違う
    document.read_document(other, eng, cache=cache)
    assert eng.calls == 3 + 2


def test_stopped_read_is_not_remembered(scan3):
    cache = document.OcrCache()
    eng = CountingOcr()
    with pytest.raises(document.Cancelled):
        document.read_document(scan3, eng, cache=cache, cancelled=lambda: eng.calls >= 1)
    assert eng.calls == 1  # 2ページ目からは読まない
    assert len(cache) == 0


def test_cache_keeps_only_a_few_files(tmp_path):
    cache = document.OcrCache(max_files=2)
    eng = CountingOcr()
    files = [make_pdf(tmp_path / f"f{i}.pdf", [[(60, 100, f"架空の書類{i}", 12)]], scanned=True) for i in range(3)]
    for f in files:
        document.read_document(f, eng, cache=cache)
    assert len(cache) == 2
    calls = eng.calls
    document.read_document(files[0], eng, cache=cache)  # いちばん古いものは忘れている
    assert eng.calls == calls + 1


def test_cache_tells_ocr_from_no_ocr(scan3):
    """OCRなしで読んだ結果（読めないページ）を、OCRありのときに使い回さない。"""
    cache = document.OcrCache()
    assert document.read_document(scan3, None, cache=cache).pages[0].source == "none"
    eng = CountingOcr()
    assert document.read_document(scan3, eng, cache=cache).pages[0].source == "ocr" and eng.calls == 3


def test_cache_writes_nothing_to_disk(scan3, tmp_path):
    before = sorted(p.name for p in tmp_path.rglob("*"))
    document.read_document(scan3, CountingOcr(), cache=document.OcrCache())
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


def test_unreadable_file_gives_a_plain_message(tmp_path):
    with pytest.raises(PdfError):
        document.read_document(tmp_path / "ない.pdf", None, cache=document.OcrCache())


def test_ocr_models_load_once_even_from_two_threads(monkeypatch):
    from kuronuri.core import ocr_engine as oe

    eng = make_tiny_ocr()
    made = []
    real = oe._session

    def slow_session(path, threads):
        made.append(path)
        threading.Event().wait(0.05)
        return real(path, threads)

    monkeypatch.setattr(oe, "_session", slow_session)
    ts = [threading.Thread(target=eng.load) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(made) == 2  # 文字検出と文字認識の2つを1回ずつ


def test_warm_up_loads_models_and_dictionary(monkeypatch):
    calls = []
    monkeypatch.setattr(namesplit, "_tokenizer", lambda: calls.append("dict"))

    class Eng:
        def load(self):
            calls.append("ocr")

    warmup.warm_up(Eng()).join(5)
    assert calls == ["dict", "ocr"]


def test_warm_up_failure_is_not_fatal_and_the_real_load_still_tells(monkeypatch, scan3):
    """先読みに失敗しても止めない。ファイルを読み込むときにもう一度読み、そこで知らせる。"""
    from kuronuri.core.detect import DictionaryError

    monkeypatch.setattr(namesplit, "_TOKENIZER", None)
    monkeypatch.setattr(namesplit, "_load_tokenizer", lambda: None)

    class Eng:
        def load(self):
            raise RuntimeError("y")

    t = warmup.warm_up(Eng())
    t.join(5)
    assert not t.is_alive()
    pdf = make_pdf(scan3.parent / "t.pdf", [LOAN_LINES])
    with pytest.raises(DictionaryError):
        document.analyze(document.read_document(pdf), None, None, [])


def test_warm_up_without_ocr(monkeypatch):
    calls = []
    monkeypatch.setattr(namesplit, "_tokenizer", lambda: calls.append("dict"))
    warmup.warm_up(None).join(5)
    assert calls == ["dict"]


def test_dictionary_is_tried_again_after_a_failure(monkeypatch):
    """辞書が一度読めなくても覚えず、次に呼んだときにもう一度読む（先読みで一度失敗しても止まりっぱなしにしない）。"""
    tries = []

    def load():
        tries.append(1)
        return None if len(tries) == 1 else "辞書"

    monkeypatch.setattr(namesplit, "_TOKENIZER", None)
    monkeypatch.setattr(namesplit, "_load_tokenizer", load)
    assert namesplit._tokenizer() is None
    assert namesplit._tokenizer() == "辞書"
    assert namesplit._tokenizer() == "辞書" and len(tries) == 2
