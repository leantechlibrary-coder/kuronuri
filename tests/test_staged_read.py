"""読み込みを速くする3点（起動したらすぐ準備／1ページ目から見せる／同じファイルは読み直さない）のテスト。
名前・住所はすべて架空のもの。"""

from __future__ import annotations

import threading

import pytest
from conftest import LOAN_LINES, make_pdf, make_tiny_ocr

from kuronuri.core import document, namesplit, warmup
from kuronuri.core.pdf_text import PENDING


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


def test_first_page_comes_first_and_the_rest_are_pending(scan3):
    stages = list(document.read_stages(scan3, CountingOcr()))
    assert len(stages) == 2
    first, full = stages
    assert first.pages[0].source == "ocr"
    assert [p.source for p in first.pages[1:]] == [PENDING, PENDING]
    assert all(not p.chars for p in first.pages[1:])
    assert not document.is_complete(first)
    assert document.is_complete(full)
    assert [p.source for p in full.pages] == ["ocr", "ocr", "ocr"]


def test_pending_pages_are_all_black_with_a_note(scan3):
    """まだ読んでいないページには白抜きが1つもない（そのまま書き出しても白い所が出ない）。"""
    first = next(iter(document.read_stages(scan3, CountingOcr())))
    a = document.analyze(first, None, None, [])
    for plan in a.plans[1:]:
        assert plan.keeps == []
        assert any("まだ読んでいます" in n for n in plan.notes)


def test_one_page_file_comes_in_one_stage(loan_pdf):
    stages = list(document.read_stages(loan_pdf, None))
    assert len(stages) == 1 and document.is_complete(stages[0])


def test_same_file_is_not_read_again(scan3):
    cache = document.OcrCache()
    eng = CountingOcr()
    full = list(document.read_stages(scan3, eng, cache=cache))[-1]
    n = eng.calls
    assert n == 3
    again = list(document.read_stages(scan3, eng, cache=cache))
    assert eng.calls == n  # OCRを呼ばない
    assert len(again) == 1 and document.is_complete(again[0])  # 覚えている分は1ページ目を先に出す必要もない
    assert [p.text for p in again[0].pages] == [p.text for p in full.pages]


def test_changed_file_is_read_again(scan3, tmp_path):
    cache = document.OcrCache()
    eng = CountingOcr()
    list(document.read_stages(scan3, eng, cache=cache))
    other = make_pdf(tmp_path / "s3.pdf", [LOAN_LINES, LOAN_LINES], scanned=True)  # 同じ名前で中身が違う
    list(document.read_stages(other, eng, cache=cache))
    assert eng.calls == 3 + 2


def test_cache_remembers_only_finished_reads(scan3):
    cache = document.OcrCache()
    it = iter(document.read_stages(scan3, CountingOcr(), cache=cache))
    next(it)  # 1ページ目だけ読んで止める
    assert len(cache) == 0


def test_cache_keeps_only_a_few_files(tmp_path):
    cache = document.OcrCache(max_files=2)
    eng = CountingOcr()
    files = [make_pdf(tmp_path / f"f{i}.pdf", [[(60, 100, f"架空の書類{i}", 12)]], scanned=True) for i in range(3)]
    for f in files:
        list(document.read_stages(f, eng, cache=cache))
    assert len(cache) == 2
    calls = eng.calls
    list(document.read_stages(files[0], eng, cache=cache))  # いちばん古いものは忘れている
    assert eng.calls == calls + 1


def test_cache_tells_ocr_from_no_ocr(scan3):
    """OCRなしで読んだ結果（読めないページ）を、OCRありのときに使い回さない。"""
    cache = document.OcrCache()
    no = list(document.read_stages(scan3, None, cache=cache))[-1]
    assert no.pages[0].source == "none"
    eng = CountingOcr()
    yes = list(document.read_stages(scan3, eng, cache=cache))[-1]
    assert yes.pages[0].source == "ocr" and eng.calls == 3


def test_cache_writes_nothing_to_disk(scan3, tmp_path):
    before = sorted(p.name for p in tmp_path.rglob("*"))
    cache = document.OcrCache()
    list(document.read_stages(scan3, CountingOcr(), cache=cache))
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


def test_reading_can_be_stopped(scan3):
    eng = CountingOcr()
    stop = {"now": False}
    it = iter(document.read_stages(scan3, eng, cancelled=lambda: stop["now"]))
    next(it)
    stop["now"] = True
    with pytest.raises(document.Cancelled):
        next(it)
    assert eng.calls == 1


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


def test_warm_up_failure_is_not_fatal(monkeypatch):
    """先読みに失敗しても止めない（読み込むときにもう一度読み、そこで分かりやすく知らせる）。"""

    def boom():
        raise RuntimeError("x")

    monkeypatch.setattr(namesplit, "_tokenizer", boom)

    class Eng:
        def load(self):
            raise RuntimeError("y")

    t = warmup.warm_up(Eng())
    t.join(5)
    assert not t.is_alive()


def test_warm_up_without_ocr(monkeypatch):
    calls = []
    monkeypatch.setattr(namesplit, "_tokenizer", lambda: calls.append("dict"))
    warmup.warm_up(None).join(5)
    assert calls == ["dict"]


def test_names_found_on_later_pages_black_page_one_only_after_the_full_read(tmp_path):
    """名前は書類全体で探す。2ページ目の「貸主　汐見篤志」で分かる「汐見酒販」は、1ページ目だけ読んだ
    時点では黒くならない。だから読み終えるまで書き出させない（画面の書き出しは is_complete で止める）。"""
    pdf_path = make_pdf(tmp_path / "a.pdf", [
        [(230, 70, "請求書", 22),
         (60, 160, "汐見酒販に対し、令和6年4月1日の代金として金100万円を支払うことを確認します。", 11),
         (60, 185, "支払期日は令和7年3月31日とします。", 11)],
        [(60, 100, "貸主　汐見篤志", 12), (60, 130, "住所　東京都千代田区架空町一丁目2番3号", 11)],
    ])
    first, full = list(document.read_stages(pdf_path, None))
    early = document.analyze(first, None, None, []).plans[0].blacks
    late = document.analyze(full, None, None, []).plans[0].blacks
    assert not document.is_complete(first) and document.is_complete(full)
    assert len(late) > len(early)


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


def test_unreadable_file_gives_a_plain_message(tmp_path):
    from kuronuri.core.pdf_text import PdfError

    with pytest.raises(PdfError):
        list(document.read_stages(tmp_path / "ない.pdf", None, cache=document.OcrCache()))
