"""試しビルドを使ってみての直し（2026-12-21）のうち、画面を使わない所のテスト。"""

from __future__ import annotations

import pytest
from conftest import make_pdf

from kuronuri.core import autoselect, doctypes, document
from kuronuri.core.layout import lines_of


# --- 事件類型の大分類 ---

def test_categories_are_five_in_order():
    cat = doctypes.load()
    assert [c.name for c in cat.categories] == ["金銭・契約", "不動産", "交通事故", "家事", "労働"]


def test_category_docs_are_union_of_its_case_types():
    cat = doctypes.load()
    kinsen = cat.category("g_kinsen")
    want = set()
    for cid in ("baibai", "kashikin", "yuzuriuke", "ukeoi", "dosan"):
        want |= set(cat.case(cid).documents)
    assert set(cat.docs_for("g_kinsen")) == want
    assert kinsen.case_types == ("baibai", "kashikin", "yuzuriuke", "ukeoi", "dosan")
    # 一覧の順に並ぶ
    order = [d.id for d in cat.doc_types]
    got = cat.docs_for("g_kinsen")
    assert list(got) == sorted(got, key=order.index)


def test_docs_overlap_between_categories_is_allowed():
    cat = doctypes.load()
    assert "naiyo_shomei_saikoku" in cat.docs_for("g_kinsen")
    assert "naiyo_shomei_saikoku" in cat.docs_for("g_fudosan")


def test_docs_for_all_and_old_case_ids():
    cat = doctypes.load()
    assert cat.docs_for(None) == tuple(d.id for d in cat.doc_types)
    assert cat.docs_for("kashikin") == cat.case("kashikin").documents  # 前の事件類型の id もそのまま使える


def test_every_case_type_is_in_some_category():
    cat = doctypes.load()
    used = {c for g in cat.categories for c in g.case_types}
    assert used == {c.id for c in cat.case_types}


def test_unknown_case_type_in_category_is_rejected():
    data = {"case_types": [], "doc_types": [], "categories": [{"id": "g", "name": "x", "case_types": ["nai"]}]}
    with pytest.raises(ValueError):
        doctypes.parse(data)


def test_classify_with_category_prefers_its_docs():
    cat = doctypes.load()
    # 「請求書」は請求書と催告書（内容証明）の両方の表題にある。大分類「金銭・契約」でも決まる
    d = doctypes.classify("請求書", cat, "g_kinsen")
    assert d is not None and d.id in cat.docs_for("g_kinsen")


# --- いちばん大きい字を表題として残す ---

TITLE_LINES = [
    (60, 120, "ご案内", 30),  # 表題の決まりの言葉にも「〜書」にも当たらない、いちばん大きい字
    (60, 170, "令和6年4月1日", 11),
    (60, 200, "このたびは、下記のとおりお知らせいたします。", 11),
    (60, 230, "住所　東京都千代田区架空町一丁目2番3号", 11),
    (60, 255, "借主　佐藤花子", 11),
]


def _plan(path, lines_spec):
    pdf = document.open_document(make_pdf(path, [lines_spec]))
    return pdf, document.analyze(pdf).plans[0]


def _kept_text(pdf, plan, text):
    from kuronuri.core.geometry import intersects

    line = next(ln for ln in lines_of(pdf.pages[0]) if text in ln.text)
    return any(intersects(b.rect, line.bbox) and b.reason.startswith("表題") for b in plan.keeps)


def test_largest_text_is_kept_as_title(tmp_path):
    pdf, plan = _plan(tmp_path / "a.pdf", TITLE_LINES)
    assert _kept_text(pdf, plan, "ご案内")


def test_largest_text_rule_only_when_clearly_larger(tmp_path):
    same = [(x, y, t, 11) for x, y, t, _ in TITLE_LINES]
    pdf, plan = _plan(tmp_path / "b.pdf", same)
    assert not _kept_text(pdf, plan, "ご案内")


def test_largest_text_that_is_a_personal_field_is_not_kept(tmp_path):
    spec = [(60, 120, "住所　東京都千代田区架空町一丁目2番3号", 24)] + TITLE_LINES[1:3]
    pdf, plan = _plan(tmp_path / "c.pdf", spec)
    line = next(ln for ln in lines_of(pdf.pages[0]) if "架空町" in ln.text)
    from kuronuri.core.geometry import intersects

    assert not any(intersects(b.rect, line.bbox) for b in plan.keeps)


def test_name_inside_largest_text_is_still_blacked(tmp_path):
    from kuronuri.core.geometry import intersects

    spec = [(60, 120, "山田太郎様へのご案内", 24)] + TITLE_LINES[1:3]
    pdf, plan = _plan(tmp_path / "d.pdf", spec)
    line = next(ln for ln in lines_of(pdf.pages[0]) if "山田" in ln.text)
    i = line.text.index("山田太郎")
    name_box = line.char_boxes[i]
    assert any(intersects(b.rect, name_box) for b in plan.blacks)


def test_largest_lines_helper_ignores_later_pages(tmp_path):
    pdf = document.open_document(make_pdf(tmp_path / "e.pdf", [TITLE_LINES[1:], TITLE_LINES]))
    page = pdf.pages[1]
    assert autoselect.largest_text_lines(lines_of(page), page) == set()


def test_seal_like_large_text_is_not_title(tmp_path):
    # 印影をOCRで読んだような大きい字（四角くまとまる・「之印」で終わる）は表題にしない
    from kuronuri.core.geometry import intersects

    spec = TITLE_LINES[1:3] + [(400, 120, "汐見", 30), (400, 152, "之印", 30), (60, 300, "架空酒販之印", 30),
                               (60, 400, "販汐見", 30), (70, 410, "敗之見", 30)]
    pdf, plan = _plan(tmp_path / "f.pdf", spec)
    for text in ("汐見", "之印", "架空酒販之印", "販汐見", "敗之見"):
        line = next(ln for ln in lines_of(pdf.pages[0]) if ln.text == text)
        assert not any(intersects(b.rect, line.bbox) and b.reason.startswith("表題") for b in plan.keeps), text
