"""表題を全ページで探す（何通かまとめたスキャンの2通目からの表題）。名前・住所はすべて架空のもの。"""

from __future__ import annotations

from conftest import make_pdf
from test_spaced_title import BODY, _page, _spaced

from kuronuri.core import autoselect, doctypes, document
from kuronuri.core.layout import lines_of


def _keeps(page, doc_type=None, all_titles=()):
    lines = lines_of(page)
    return {p.line.norm: p.reason for p in autoselect.pick_lines(lines, page, doc_type, all_titles)}


def _all_titles():
    cat = doctypes.load()
    return tuple(k for d in cat.doc_types for k in d.title_keywords)


def test_title_on_second_page_is_kept():
    page = _page([(230, 70, "請求書", 22, 0)] + BODY, index=1)
    assert _keeps(page, None, _all_titles()).get("請求書", "").startswith("表題")


def test_second_document_of_another_type_keeps_its_title():
    """1ページ目で決まった書類の種類（借用書）の表題の言葉になくても、2通目の表題（レシート）は残す。"""
    cat = doctypes.load()
    loan = cat.doc("kinsen_shohi")
    page = _page([(230, 70, "レシート", 22, 0)] + BODY, index=1)
    assert _keeps(page, loan, _all_titles()).get("レシート", "").startswith("表題")


def test_large_title_on_second_page_is_kept():
    page = _page([(150, 60, "事故状況のご案内", 22, 0)] + BODY, index=2)
    assert _keeps(page, None, ()).get("事故状況のご案内", "").startswith("表題")


def test_names_and_addresses_at_top_of_later_pages_stay_black():
    """続きのページの上のほうにある氏名・住所・屋号は、表題とみない。"""
    rows = [
        (60, 60, "借主　佐藤花子", 12, 0),
        (60, 85, "住所　東京都千代田区架空町一丁目2番3号", 12, 0),
        (150, 110, "汐見商店", 24, 0),  # 大きく書いた屋号
        (150, 150, "鷺沼　康平", 24, 0),  # 大きく書いた名前
    ] + _spaced(100, 200, "山田太郎", 24, 60) + BODY
    page = _page(rows, index=1)
    keeps = _keeps(page, None, _all_titles())
    for text in ("借主佐藤花子", "住所東京都千代田区架空町一丁目2番3号", "汐見商店", "鷺沼康平"):
        assert not keeps.get(text, "").startswith("表題"), text
    assert not any(ch in keeps for ch in "山田太郎")


def test_sentence_with_a_title_word_on_a_later_page_is_not_a_title():
    """続きのページの文の中に「請求書」などの言葉があっても、表題にはしない（文は本文の決まりで見る）。"""
    page = _page([(60, 60, "上記の請求書のとおり、お支払いください。", 12, 0)] + BODY, index=1)
    lines = lines_of(page)
    assert not autoselect.is_title(lines[0], page, None, _all_titles())


def test_field_labels_with_title_words_on_later_pages_are_not_titles():
    """「振込先」「ご請求金額　50,000円」は表題の言葉（振込・ご請求）を含むが、続きのページでは表題にしない。"""
    for text in ("振込先", "ご請求金額　50,000円", "連帯保証人の方へ"):
        page = _page([(60, 60, text, 12, 0)] + BODY, index=1)
        assert not autoselect.is_title(lines_of(page)[0], page, None, _all_titles()), text


def test_name_before_a_title_word_on_later_pages_stays_black(tmp_path):
    """「鷺沼里美　連帯保証人」のように、名前のあとに表題の言葉（保証人・振込・通帳など）が来る行は、
    2ページ目からも表題にしない（中の名前は黒く塗る決まりに当たらないため、表題にすると見えてしまう）。"""
    for text in ("鷺沼里美　連帯保証人", "鷺沼康平　出勤簿", "汐見商店　振込", "鷺沼里美　通帳", "汐見商店請求書"):
        page = _page([(60, 60, text, 12, 0)] + BODY, index=1)
        assert not autoselect.is_title(lines_of(page)[0], page, None, _all_titles()), text
    pdf = make_pdf(tmp_path / "g.pdf", [
        [(230, 70, "借用書", 22), (60, 160, "私は、令和6年4月1日、金100万円を借り受けました。", 11)],
        [(60, 60, "鷺沼里美　連帯保証人", 12), (60, 160, "上記の債務を連帯して保証します。", 11)],
    ])
    plan = document.analyze(document.open_document(pdf), None, None, []).plans[1]
    assert not any(b.reason.startswith("表題") for b in plan.keeps)


def test_titles_on_later_pages_without_names_are_kept():
    for text in ("請求書", "レシート", "登記事項証明書", "損害賠償額総括表", "普通預金通帳", "交通事故証明書"):
        page = _page([(60, 60, text, 12, 0)] + BODY, index=1)
        assert autoselect.is_title(lines_of(page)[0], page, None, _all_titles()), text


def test_later_page_titles_stay_black_without_dictionary(monkeypatch):
    from kuronuri.core import namesplit

    monkeypatch.setattr(namesplit, "_tokenizer", lambda: None)
    page = _page([(60, 60, "請求書", 12, 0)] + BODY, index=1)
    assert not autoselect.is_title(lines_of(page)[0], page, None, _all_titles())


def test_bundle_of_documents_keeps_each_title(tmp_path):
    """借用書・領収書・請求書の3通を1つにしたPDF。どの表題も白く残り、名前は黒い。"""
    pdf = make_pdf(tmp_path / "b.pdf", [
        [(230, 70, "借用書", 22), (60, 120, "貸主　山田太郎　殿", 12),
         (60, 160, "私は、貸主山田太郎から、令和6年4月1日、金100万円を借り受けました。", 11)],
        [(230, 70, "領収書", 22), (60, 120, "汐見篤志　様", 12), (60, 160, "金額　12,000円", 12)],
        [(230, 70, "請求書", 22), (60, 120, "鷺沼康平　様", 12), (60, 160, "ご請求金額　50,000円", 12)],
    ])
    a = document.analyze(document.open_document(pdf), None, None, [])
    for plan, title in zip(a.plans, ("借用書", "領収書", "請求書")):
        assert any(b.reason.startswith("表題") for b in plan.keeps), title


def test_first_page_title_with_a_shop_or_person_name_stays_black():
    """2026-12-23 Opuさん「黒くします」: 1ページ目も、名前や屋号を含む表題の行は表題にしない（中の名前が黒くならないため）。"""
    for text in ("汐見商店請求書", "山田太郎の陳述書", "鷺沼里美　連帯保証人"):
        page = _page([(200, 60, text, 20, 0)] + BODY)
        assert not autoselect.is_title(lines_of(page)[0], page, None, _all_titles()), text
        assert not _keeps(page, None, _all_titles()).get(lines_of(page)[0].norm, "").startswith("表題"), text


def test_first_page_titles_without_names_are_still_kept():
    for text in ("請求書", "金銭消費貸借契約書", "領収書", "全部事項証明書", "損害賠償額総括表", "通知書"):
        page = _page([(200, 60, text, 20, 0)] + BODY)
        assert autoselect.is_title(lines_of(page)[0], page, None, _all_titles()), text


def test_named_title_line_is_not_kept_by_a_document_item_either():
    """「汐見商店解雇予告通知書」は、解雇予告通知書の項目（通知日など）の決まりでも白く残さない。"""
    cat = doctypes.load()
    for doc_id, text in (("kaiko_tsuchi", "汐見商店解雇予告通知書"), ("songai_ichiran", "山田太郎損害額一覧表")):
        page = _page([(150, 60, text, 20, 0)] + BODY)
        assert lines_of(page)[0].norm not in _keeps(page, cat.doc(doc_id), _all_titles()), text
