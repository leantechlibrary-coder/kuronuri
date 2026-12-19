"""消しすぎを止める決まり（号証番号・文の中の欄の語・欄の中の日付・書類の種類）と、
文中の名前（屋号・肩書きつきの名前）を黒くする決まりのテスト。名前・住所はすべて架空のもの。"""

from __future__ import annotations

from conftest import make_pdf
from kuronuri.core import doctypes, document, redact
from kuronuri.core.geometry import intersects
from kuronuri.core.layout import lines_of


def _line(pdf, needle, page=0):
    return next(ln for ln in lines_of(pdf.pages[page]) if needle in ln.text)


def _kept(plan, line):
    return any(intersects(b.rect, line.bbox) for b in plan.keeps)


def _box_of(line, word):
    """word の字の四角（char_boxes は空白を飛ばして並ぶので、空白を数えずに位置を合わせる）。"""
    i = line.text.index(word)
    k = sum(1 for c in line.text[:i] if c.strip())
    return line.char_boxes[k:k + len(word.replace(" ", ""))]


def _blacked(plan, line, word):
    return all(any(intersects(b.rect, cb) for b in plan.blacks) for cb in _box_of(line, word))


def _visible(plan, line, word):
    return all(any(intersects(b.rect, cb) for b in plan.keeps) and
               not any(intersects(b.rect, cb) for b in plan.blacks) for cb in _box_of(line, word))


CONTRACT = [
    (470, 40, "甲第2号証", 11),
    (200, 80, "金銭消費貸借契約書", 18),
    (60, 130, "第2条（交付）", 11),
    (60, 150, "甲は、令和6年5月1日、前条の金員を乙の指定する口座に振り込む方法により", 10),
    (60, 170, "毎月末日限り金5万円ずつ（20回）、甲の指定する次の口座に振り込む方法により", 10),
    (60, 190, "乙は、住所、電話番号その他の届出事項に変更があったときは、直ちに届け出る。", 10),
    (60, 260, "甲（貸主）", 11),
    (60, 280, "住所　東京都千代田区架空町一丁目2番3号", 11),
    (60, 300, "生年月日　昭和50年1月2日", 11),
    (60, 320, "乙　運転免許証　第000011112222号　確認日 令和6年5月1日　確認者 北条", 10),
]


def test_exhibit_number_is_kept(tmp_path):
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [CONTRACT]))
    plan = document.analyze(pdf, case_id="kashikin").plans[0]
    assert _kept(plan, _line(pdf, "甲第2号証"))
    assert not _kept(plan, _line(pdf, "甲（貸主）"))


def test_sentences_with_field_words_are_kept_but_fields_are_not(tmp_path):
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [CONTRACT]))
    plan = document.analyze(pdf, case_id="kashikin").plans[0]
    for needle in ("甲は、令和6年5月1日", "毎月末日限り金5万円", "乙は、住所、電話番号"):
        assert _kept(plan, _line(pdf, needle)), needle
    for needle in ("住所　東京都", "生年月日"):
        assert not _kept(plan, _line(pdf, needle)), needle


def test_only_the_date_is_kept_in_a_field_line(tmp_path):
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [CONTRACT]))
    plan = document.analyze(pdf, case_id="kashikin").plans[0]
    ln = _line(pdf, "確認日")
    assert _visible(plan, ln, "令和6年5月1日")
    assert not any(intersects(b.rect, cb) for b in plan.keeps for cb in _box_of(ln, "000011112222"))
    assert not any(intersects(b.rect, cb) for b in plan.keeps for cb in _box_of(ln, "北条"))
    # 生年月日の行の日付は残さない
    birth = _line(pdf, "生年月日")
    assert not any(intersects(b.rect, cb) for b in plan.keeps for cb in _box_of(birth, "昭和50年1月2日"))


def test_invoice_is_not_taken_for_a_demand_letter():
    head = "甲第3号証の1\n請求書\n請求日　令和7年6月30日"
    body = head + "\n小計　100,000\n消費税（10%）　10,000\nお支払期限　令和7年7月31日\n登録番号　T0000000000000"
    assert doctypes.classify(head, case_id="kashikin", body_text=body).id == "seikyusho"
    # 内容証明の催告書は催告書のまま
    letter = "催告書\n貴殿に対し、本書到達後7日以内に支払うよう催告します。"
    assert doctypes.classify(letter, case_id="kashikin", body_text=letter).id == "naiyo_shomei_saikoku"


def test_receipt_title_wins_over_words_in_its_note():
    head = "領収書\n金30,000円\n但し令和6年5月1日付金銭消費貸借契約に基づく返済金として"
    assert doctypes.classify(head, case_id="kashikin", body_text=head).id == "ryoshusho"


def test_role_and_name_in_a_sentence_is_blacked(tmp_path):
    lines = [(60, 100, "・ご不明な点は担当の柴崎までお問い合わせください。", 11),
             (60, 130, "・ご不明な点は担当の部署までお問い合わせください。", 11)]
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [lines]))
    plan = document.analyze(pdf).plans[0]
    assert _blacked(plan, _line(pdf, "柴崎"), "柴崎")
    assert _visible(plan, _line(pdf, "部署"), "部署")


def test_surname_found_elsewhere_hides_shop_names(tmp_path):
    p1 = [
        (60, 100, "さらに、私が営む北条商店は、貴殿が営む居酒屋ほうじょ", 11),
        (60, 120, "うに対し、酒類を売り渡しましたが、その代金が未払いです。", 11),
        (60, 140, "乙は、乙の営む飲食店「やきとり大吉」の事業に従事していた。", 11),
    ]
    p2 = [(60, 100, "通知人　北条一郎", 11)]
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [p1, p2]))
    plan = document.analyze(pdf).plans[0]
    first = _line(pdf, "北条商店")
    assert _blacked(plan, first, "北条商店")
    # 行をまたいだ屋号（居酒屋ほうじょ／う）も、業種の語ごと黒くする
    assert _blacked(plan, first, "居酒屋ほうじょ")
    assert _blacked(plan, _line(pdf, "うに対し"), "う")
    # 名前の見つからない屋号はそのまま（当てずっぽうに黒くしない）
    assert _visible(plan, _line(pdf, "大吉"), "やきとり大吉")


def test_one_letter_surnames_are_not_spread():
    assert redact.surnames_of([], ["通知人　林　一郎"]) == set()


# --- レビューで見つかった穴（PR #3） ---

import pytest  # noqa: E402


@pytest.mark.parametrize("text, secret", [
    ("乙は、本人確認のため運転免許証（第123456789012号）を提示し、甲はこれを確認した。", "123456789012"),
    ("乙は、健康保険証（記号1234番号56）を提示し、甲はこれを写しとして保管する。", "1234"),
    ("乙は、架空銀行架空支店の口座から、毎月の分割金を支払うものとする。", "架空支店"),
    ("乙は、整理番号20240512を付した書面により、甲に通知するものとする。", "20240512"),
])
def test_id_numbers_and_banks_in_sentences_stay_black(tmp_path, text, secret):
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [[(40, 100, text, 10)]]))
    plan = document.analyze(pdf).plans[0]
    ln = _line(pdf, secret)
    assert not any(intersects(b.rect, cb) for b in plan.keeps for cb in _box_of(ln, secret)) \
        or _blacked(plan, ln, secret)


@pytest.mark.parametrize("text, secret", [
    ("乙は、住所東京都千代田区架空町一丁目2番3号に転居したことを甲に届け出た。", "千代田区架空町"),
    ("乙は、電話番号03-1234-5678に連絡があったときは、直ちに甲に知らせる。", "03-1234-5678"),
    ("乙は、口座番号1234567の普通預金から、毎月の分割金を支払うものとする。", "1234567"),
])
def test_personal_data_inside_kept_sentences_is_blacked(tmp_path, text, secret):
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [[(40, 100, text, 10)]]))
    plan = document.analyze(pdf).plans[0]
    ln = _line(pdf, secret)
    assert not any(not any(intersects(b.rect, cb) for b in plan.blacks)
                   and any(intersects(b.rect, cb) for b in plan.keeps) for cb in _box_of(ln, secret))


@pytest.mark.parametrize("text, date", [
    ("借主　佐藤花子（昭和50年1月2日）", "昭和50年1月2日"),
    ("連帯保証人　鈴木次郎　昭和50年1月2日", "昭和50年1月2日"),
    ("運転免許証　第000011112222号　昭和50年1月2日", "昭和50年1月2日"),
    ("住所　東京都架空区1-2-3　1975年1月2日", "1975年1月2日"),
])
def test_unlabeled_dates_in_field_lines_stay_black(tmp_path, text, date):
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [[(60, 100, text, 11)]]))
    plan = document.analyze(pdf).plans[0]
    ln = _line(pdf, date)
    assert not any(intersects(b.rect, cb) for b in plan.keeps for cb in _box_of(ln, date))


@pytest.mark.parametrize("text, word", [
    ("本条の定めがいまいちあいまいなときは、ながい期間を要する。", "いまいち"),
    ("本件の料理はおいしいと評判であった。", "おいしい"),
])
def test_surname_readings_do_not_black_common_words(text, word):
    words = {"いまい", "イマイ", "ながい", "ナガイ", "いしい", "イシイ"}
    hits = redact.spread_names(text, words)
    s = text.index(word)
    assert not any(h.start < s + len(word) and h.end > s for h in hits)


def test_missing_name_dictionary_stops_instead_of_skipping(monkeypatch, tmp_path):
    from kuronuri.core import detect, namesplit

    monkeypatch.setattr(namesplit, "_tokenizer", lambda: None)
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [[(60, 100, "担当の柴崎までご連絡ください。", 11)]]))
    det = redact.make_detector([])
    det.use_candidates = False  # 推定を使わない形でも、辞書がなければ止まる
    with pytest.raises(detect.DictionaryError):
        redact.find_blacks_doc(pdf.pages, det)


@pytest.mark.parametrize("body, shop", [
    ("鷺沼は、期限を過ぎても支払をしていない。", "鷺沼"),
    ("乙の営む「居酒屋さぎぬま」の売上から支払う。", "居酒屋さぎぬま"),
    ("乙の営むさぎぬま酒店の売上から支払う。", "さぎぬま酒店"),
    ("乙の営むスナックさぎぬまの売上から支払う。", "スナックさぎぬま"),
])
def test_party_name_before_honorific_gives_surname(tmp_path, body, shop):
    pages = [[(40, 100, body, 11)], [(60, 100, "被通知人　鷺沼康平　殿", 11)]]
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", pages))
    plan = document.analyze(pdf).plans[0]
    assert _blacked(plan, _line(pdf, shop), shop)


def test_year_month_without_day_is_not_a_number(tmp_path):
    text = "乙は、甲に対し、2024年4月から2026年9月まで、甲の指定する口座に振り込む方法により支払う。"
    pdf = document.open_document(make_pdf(tmp_path / "a.pdf", [[(30, 100, text, 9)]]))
    plan = document.analyze(pdf).plans[0]
    assert _kept(plan, _line(pdf, "2024年4月"))
