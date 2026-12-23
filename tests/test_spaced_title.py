"""字間のあいた表題（OCRが1字ずつ別の行に読む）と、「表」で終わる表題。名前・住所はすべて架空のもの。"""

from __future__ import annotations

from kuronuri.core import autoselect, doctypes, document
from kuronuri.core.layout import lines_of
from kuronuri.core.pdf_text import Char, PageText, PdfDoc


def _page(rows: list[tuple[float, float, str, float, float]], index: int = 0) -> PageText:
    """rows：[(x, y, 文字, 字の大きさ, 字の間)]。1行ずつ改行で区切る（OCRが読んだ行と同じ形）。"""
    chars: list[Char] = []
    for x, y, text, size, gap in rows:
        for i, ch in enumerate(text):
            x0 = x + i * (size + gap)
            chars.append(Char(ch, (x0, y, x0 + size, y + size)))
        chars.append(Char("\n", None))
    return PageText(index, 595, 842, chars, "ocr")


def _spaced(x, y, text, size, gap):
    """1字ずつ別の行（OCRが字間のあいた表題をこう読む）。"""
    return [(x + i * (size + gap), y, ch, size, 0) for i, ch in enumerate(text)]


BODY = [
    (60, 160, "金額　12,000円", 12, 0),
    (60, 190, "但し　事務用品代として", 12, 0),
    (60, 220, "令和6年5月10日", 12, 0),
]


def _keeps(page: PageText, doc_type=None) -> dict[str, str]:
    lines = lines_of(page)
    return {p.line.norm: p.reason for p in autoselect.pick_lines(lines, page, doc_type)}


def test_spaced_title_letters_are_joined_and_kept():
    page = _page(_spaced(146, 55, "領収書", 31, 72) + BODY)
    keeps = _keeps(page)
    for ch in "領収書":
        assert ch in keeps, ch
    groups = autoselect.spaced_title_groups(lines_of(page), page)
    assert ["".join(lines_of(page)[i].norm for i in g) for g in groups] == ["領収書"]


def test_spaced_title_of_eight_letters():
    page = _page(_spaced(40, 60, "損害賠償額総括表", 20, 40) + BODY)
    keeps = _keeps(page)
    assert all(ch in keeps for ch in "損害賠償額総括表")


def test_spaced_name_stays_black():
    """字間をあけて大きく書いた名前は、つないでも名前なので黒のまま。"""
    page = _page(_spaced(150, 60, "山田太郎", 24, 60) + BODY)
    keeps = _keeps(page)
    assert not any(ch in keeps for ch in "山田太郎")
    assert autoselect.spaced_title_groups(lines_of(page), page) == []


def test_spaced_shop_name_stays_black():
    page = _page(_spaced(150, 60, "汐見商店", 24, 60) + BODY)
    assert autoselect.spaced_title_groups(lines_of(page), page) == []


def test_letters_not_in_one_row_are_not_joined():
    """高さがずれた字や、大きさの違う字はつながない。"""
    rows = [(146, 55, "領", 31, 0), (250, 120, "収", 31, 0), (353, 55, "書", 12, 0)] + BODY
    page = _page(rows)
    assert autoselect.spaced_title_groups(lines_of(page), page) == []


def test_far_apart_letters_are_not_joined():
    """字の間が広すぎるもの（字の高さの5倍より広い）はつながない。"""
    page = _page(_spaced(20, 55, "領収書", 20, 200) + BODY)
    assert autoselect.spaced_title_groups(lines_of(page), page) == []


def test_spaced_title_only_at_page_top():
    low = _page(_spaced(146, 500, "領収書", 31, 72) + BODY)
    assert autoselect.spaced_title_groups(lines_of(low), low) == []
    # 2ページ目からも探す（何通かまとめたスキャンの2通目の表題）
    second = _page(_spaced(146, 55, "領収書", 31, 72) + BODY, index=1)
    assert len(autoselect.spaced_title_groups(lines_of(second), second)) == 1


def test_spaced_personal_field_label_is_not_a_title():
    """「氏 名」「住 所」のような欄の見出しを字間をあけて書いたものは表題にしない。"""
    page = _page(_spaced(60, 60, "氏名", 20, 40) + _spaced(300, 60, "住所", 20, 40) + BODY)
    assert autoselect.spaced_title_groups(lines_of(page), page) == []


def test_spaced_title_counts_for_doc_type():
    """つないだ表題で書類の種類も当てる（1字ずつの行のままでは「領収書」が見つからない）。"""
    page = _page(_spaced(146, 55, "領収書", 31, 72) + BODY)
    pdf = PdfDoc(path=None, pages=[page])
    assert "領収書" in document.head_text(pdf)
    a = document.analyze(pdf, None, None, [])
    assert a.doc_type is not None and a.doc_type.id == "ryoshusho"


def test_title_ending_in_hyo_is_kept():
    page = _page([(150, 60, "損害賠償額総括表", 20, 0)] + BODY)
    keeps = _keeps(page)
    assert keeps.get("損害賠償額総括表", "").startswith("表題")
    line = lines_of(page)[0]
    assert autoselect.is_title(line, page, None, ())  # 字の大きさによらず「表」で終わる表題とみる


def test_hyo_tail_does_not_keep_representative_or_announcement():
    """「代表」「発表」で終わる行（代表者名の見出しなど）は表題にしない。"""
    for text in ("株式会社架空商事　代表", "結果発表"):
        page = _page([(60, 60, text, 12, 0)] + BODY)
        lines = lines_of(page)
        assert not autoselect.is_title(lines[0], page, None, ()), text


def test_sokatsuhyo_is_a_traffic_accident_document():
    cat = doctypes.load()
    assert any("損害賠償額総括表" in cat.doc(d).title_keywords for d in cat.docs_for("kotsujiko"))
    page = _page([(150, 60, "損害賠償額総括表", 20, 0)] + [(60, 160, "治療費　100,000円", 12, 0),
                                                       (60, 190, "合計　450,000円", 12, 0)])
    a = document.analyze(PdfDoc(path=None, pages=[page]), None, "g_kotsujiko", [])
    assert a.doc_type is not None and "損害賠償額総括表" in a.doc_type.title_keywords


def test_spaced_title_stays_black_without_dictionary(monkeypatch):
    """辞書が読めないときは、字間のあいた字を表題とみない（黒のまま）。"""
    from kuronuri.core import namesplit

    monkeypatch.setattr(namesplit, "_tokenizer", lambda: None)
    page = _page(_spaced(146, 55, "領収書", 31, 72) + BODY)
    assert autoselect.spaced_title_groups(lines_of(page), page) == []
    assert "表題（字間のあいた字）" not in _keeps(page).values()
