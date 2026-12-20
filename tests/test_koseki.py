"""戸籍（全部事項証明書）の白抜きのテスト。名前・本籍・場所はすべて架空のもの。

Opuさんの決めたこと（2026-12-20）: 戸籍は事件ごとに要る日付が違う（相続は死亡日、離婚は婚姻日・離婚日、
養育費・婚姻費用は子の出生日）ので、日付はみな白で残す。名前・本籍・出生地・死亡地・届出人・従前戸籍は黒。
"""

from __future__ import annotations

from conftest import make_pdf
from kuronuri.core import document
from kuronuri.core.geometry import intersects
from kuronuri.core.layout import lines_of

KOSEKI = [
    (230, 50, "全部事項証明", 18),
    (60, 90, "本　　籍　東京都千代田区架空町一丁目2番地", 10),
    (60, 108, "氏　　名　甲野　太郎", 10),
    (60, 130, "戸籍事項", 10),
    (60, 148, "戸籍編製　【編製日】平成20年4月1日", 10),
    (60, 170, "戸籍に記録されている者　【名】太郎", 10),
    (60, 188, "【生年月日】昭和55年1月2日　【配偶者区分】夫", 10),
    (60, 206, "【父】甲野一郎", 10),
    (60, 224, "【母】甲野花子", 10),
    (60, 242, "【続柄】長男", 10),
    (60, 264, "身分事項", 10),
    (60, 282, "出　　生　【出生日】昭和55年1月2日", 10),
    (60, 300, "【出生地】東京都千代田区", 10),
    (60, 318, "【届出日】昭和55年1月10日", 10),
    (60, 336, "【届出人】父", 10),
    (60, 358, "婚　　姻　【婚姻日】平成20年4月1日", 10),
    (60, 376, "【配偶者氏名】乙川梅子", 10),
    (60, 394, "【従前戸籍】東京都港区架空二丁目3番地　乙川次郎", 10),
    (60, 416, "離　　婚", 10),
    (60, 434, "【離婚日】令和3年6月1日", 10),
    (60, 456, "死　　亡", 10),
    (60, 474, "【死亡日】令和6年3月1日", 10),
    (60, 492, "【死亡地】東京都千代田区", 10),
    (60, 510, "【届出人】親族　甲野次郎", 10),
]


def _line(pdf, needle):
    return next(ln for ln in lines_of(pdf.pages[0]) if needle in ln.text)


def _kept(plan, line):
    return any(intersects(b.rect, line.bbox) for b in plan.keeps)


def _analyze(tmp_path, case_id):
    pdf = document.open_document(make_pdf(tmp_path / "k.pdf", [KOSEKI]))
    a = document.analyze(pdf, case_id=case_id)
    return pdf, a


def test_family_register_is_classified_as_koseki(tmp_path):
    for case_id in (None, "rikon_konpi", "isan_bunkatsu"):
        _, a = _analyze(tmp_path, case_id)
        assert a.doc_type.id == "koseki", case_id


def test_family_register_keeps_the_dates_each_case_needs(tmp_path):
    pdf, a = _analyze(tmp_path, "isan_bunkatsu")
    plan = a.plans[0]
    for needle in ("【出生日】", "【婚姻日】", "【離婚日】", "【死亡日】", "【届出日】昭和55年", "【編製日】", "【続柄】"):
        assert _kept(plan, _line(pdf, needle)), needle


def test_family_register_blacks_names_domicile_and_places(tmp_path):
    pdf, a = _analyze(tmp_path, "rikon_konpi")
    plan = a.plans[0]
    for needle in ("本　　籍", "氏　　名", "【名】太郎", "【生年月日】", "【父】", "【母】", "【出生地】",
                   "【届出人】父", "【配偶者氏名】", "【従前戸籍】", "【死亡地】", "【届出人】親族"):
        assert not _kept(plan, _line(pdf, needle)), needle
