"""街弁でよく扱う5類型（交通事故・離婚・相続・労働・建物明渡し）の書類の一覧のテスト。

書類の項目の一覧（data/doc_types.json）だけを見るので、PDFもOCRも使わない。
"""

from __future__ import annotations

import pytest

from kuronuri.core import doctypes

NEW_CASES = {
    "kotsujiko": {"jiko_shomei", "jiko_jokyo", "shindansho", "shinryo_meisai", "kyugyo_songai",
                  "shuri_mitsumori", "ryoshusho"},
    "rikon_konpi": {"koseki", "gensen", "kazei", "kakutei", "kyuyo_meisai", "tsucho_furikomi"},
    "isan_bunkatsu": {"koseki", "igonsho", "zandaka", "toki_jiko", "hyoka_shomei", "tsucho_furikomi"},
    "rodo": {"rodo_joken", "kyuyo_meisai", "time_card", "shugyo_kisoku", "chingin_daicho", "kaiko_tsuchi",
             "kaiko_riyu"},
}
# 今回あらたに足した書類（通帳・登記などの前からある書類は含めない）
EXISTING = {"ryoshusho", "tsucho_furikomi", "toki_jiko", "hyoka_shomei"}
NEW_DOCS = set().union(*NEW_CASES.values()) - EXISTING


@pytest.mark.parametrize("case_id", sorted(NEW_CASES))
def test_new_case_types_have_their_documents_and_sources(case_id):
    cat = doctypes.load()
    case = cat.case(case_id)
    assert case is not None, case_id
    assert set(case.documents) == NEW_CASES[case_id]
    assert case.sources, case_id
    for s in case.sources:
        assert s in cat.sources, (case_id, s)


def test_every_new_doc_type_has_a_source_url():
    # AGENTS.md: doc_types.json の項目には出典のURLをつける
    cat = doctypes.load()
    assert len(NEW_DOCS) == 19
    for doc_id in NEW_DOCS:
        d = cat.doc(doc_id)
        assert d is not None, doc_id
        assert d.sources, doc_id
        for s in d.sources:
            assert cat.sources[s]["url"].startswith("https://"), (doc_id, s)


def test_akewatashi_case_now_includes_delivery_proof_and_rent_record():
    case = doctypes.load().case("chintai_akewatashi")
    assert "haitatsu_shomei" in case.documents
    assert "tsucho_furikomi" in case.documents


@pytest.mark.parametrize("title, expected", [
    ("交通事故証明書", "jiko_shomei"),
    ("事故発生状況報告書", "jiko_jokyo"),
    ("診断書", "shindansho"),
    ("後遺障害診断書", "shindansho"),
    ("診療報酬明細書", "shinryo_meisai"),
    ("休業損害証明書", "kyugyo_songai"),
    ("給与所得の源泉徴収票", "gensen"),
    ("令和7年度 市民税・県民税 課税証明書", "kazei"),
    ("所得税及び復興特別所得税の確定申告書", "kakutei"),
    ("給与明細書", "kyuyo_meisai"),
    ("遺言書", "igonsho"),
    ("遺言公正証書", "igonsho"),
    ("残高証明書", "zandaka"),
    ("労働条件通知書", "rodo_joken"),
    ("雇用契約書", "rodo_joken"),
    ("タイムカード", "time_card"),
    ("就業規則", "shugyo_kisoku"),
    ("賃金台帳", "chingin_daicho"),
    ("解雇通知書", "kaiko_tsuchi"),
    ("解雇予告通知書", "kaiko_tsuchi"),
    ("解雇理由証明書", "kaiko_riyu"),
    ("除籍全部事項証明書", "koseki"),
    ("改製原戸籍謄本", "koseki"),
])
def test_classify_new_titles(title, expected):
    assert doctypes.classify(title).id == expected


def test_notice_titles_do_not_fall_into_the_demand_letter():
    # 催告書（内容証明）の表題の手がかり「通知書」より、解雇・労働条件の言葉を先に取る
    assert doctypes.classify("解雇通知書").id != "naiyo_shomei_saikoku"
    assert doctypes.classify("労働条件通知書").id != "naiyo_shomei_saikoku"


def test_family_register_and_land_register_share_a_title_but_body_decides():
    # 戸籍も登記も表題は「全部事項証明書」。1ページ目の項目の当たりで分ける
    koseki_body = "戸籍事項 戸籍編製 【編製日】令和2年4月1日 婚姻 【婚姻日】令和2年4月1日 【続柄】長男"
    land_body = "表題部 所在 地番 地目 地積 権利部（甲区） 所有権移転 原因 売買"
    assert doctypes.classify("全部事項証明書", body_text=koseki_body).id == "koseki"
    assert doctypes.classify("全部事項証明書", body_text=land_body).id == "toki_jiko"
    # 本文がなければ、これまでどおり登記（一覧の先にある方）
    assert doctypes.classify("全部事項証明書（建物）").id == "toki_jiko"


def test_repair_estimate_and_plain_estimate_are_told_apart_by_body():
    repair = "車名 型式 部品 工賃 板金 塗装 合計"
    assert doctypes.classify("御見積書", body_text=repair).id == "shuri_mitsumori"
    assert doctypes.classify("修理見積書").id == "shuri_mitsumori"
    assert doctypes.classify("御見積書", body_text="工事名 仕様 数量 単価 有効期限").id == "mitsumori"


def test_items_keep_the_lines_an_ai_needs():
    cat = doctypes.load()

    def hit(doc_id, text):
        return [it.label for it in cat.doc(doc_id).items if it.matches(doctypes._norm(text))]

    assert hit("jiko_shomei", "発生日時 令和7年3月1日 午前10時頃")
    assert hit("gensen", "支払金額 4,800,000")
    assert hit("time_card", "出勤 9:02 退勤 21:15")
    assert hit("kaiko_riyu", "就業規則第59条第3号に該当するため")
    assert hit("zandaka", "令和7年3月1日現在の残高")
