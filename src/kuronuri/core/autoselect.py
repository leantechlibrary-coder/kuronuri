"""自動の白抜き：どの行をAIに見せるかを、PCの中だけで決める（外には何も送らない）。

残す行
- 表題（1ページ目の上のほうの短い行で、書類の名前らしいもの）
- 日付・金額のある行
- 本文の段落（条項・番号付きの項目、かなの混ざった長めの行）
- その書類の種類で必ず書かれる項目（data/doc_types.json）の行。見出しだけの短い行は次の行も残す

残さない行（手で囲めば白抜きにできる）
- 住所・電話・口座・生年月日などの欄、署名欄・当事者欄の短い行
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .doctypes import DocType
from .geometry import Rect, clip, expand
from .layout import Line
from .pdf_text import PageText

_KANJI_NUM = "〇一二三四五六七八九十百千"
RE_DATE = re.compile(
    r"(?:令和|平成|昭和|大正|R|H|S)\s*(?:元|\d{1,2}|[" + _KANJI_NUM + r"]{1,3})\s*[年.\-/]\s*\d{1,2}\s*[月.\-/]\s*\d{1,2}"
    r"|(?:令和|平成|昭和)[元" + _KANJI_NUM + r"]{1,3}年[" + _KANJI_NUM + r"]{1,3}月[" + _KANJI_NUM + r"]{1,3}日"
    r"|\d{4}\s*[年/\-.]\s*\d{1,2}\s*[月/\-.]\s*\d{1,2}"
    r"|\d{1,2}月\d{1,2}日"
)
RE_AMOUNT = re.compile(
    r"[¥￥]\s*\d|\d[\d,]*\s*(?:円|万円|千円)|金[\d,一二三四五六七八九十百千万億壱弐参拾〇]+円|[一二三四五六七八九十百千万億壱弐参拾]+円"
)
RE_CLAUSE = re.compile(r"^(?:第\d+条|第[" + _KANJI_NUM + r"]+条|\(\d+\)|（\d+）|\d+[.．、)]|[①-⑳]|[" + _KANJI_NUM + r"]+[、.．])")
RE_KANA = re.compile(r"[ぁ-ゖ]")
TITLE_TAIL = re.compile(r"(?:書|証|証書|契約|通知|明細|証明|目録|覚書|合意書|請書|報告)$")

# 個人の情報が書かれる欄。自動では残さない（白抜きの中で黒くし損ねても漏れないように）
RE_PERSONAL_FIELD = re.compile(
    r"住所|所在地|本店|居所|本籍|電話|TEL|Tel|FAX|Fax|ファクス|ファックス|携帯|メール|E-?mail|e-?mail|"
    r"口座|銀行|信用金庫|支店|生年月日|署名|記名|捺印|押印|㊞|\(印\)|（印）|マイナンバー|個人番号|免許証|保険証"
)
PARTY_ROLES = (
    "貸主", "借主", "売主", "買主", "賃貸人", "賃借人", "注文者", "請負人", "発注者", "受注者", "譲渡人", "譲受人",
    "保証人", "連帯保証人", "債権者", "債務者", "原告", "被告", "申立人", "相手方", "代表者", "代表取締役",
    "差出人", "受取人", "通知人", "被通知人", "甲", "乙", "丙", "丁", "氏名", "名称", "宛先", "殿", "様",
)
RE_PARTY_HEAD = re.compile(r"^[\(（【\[]?(?:" + "|".join(sorted(PARTY_ROLES, key=len, reverse=True)) + r")")

BODY_MIN_CHARS = 12
TITLE_MAX_CHARS = 25
LABEL_MAX_CHARS = 10


@dataclass
class Pick:
    line: Line
    reason: str


def is_personal_field(line: Line) -> bool:
    n = line.norm
    if RE_PERSONAL_FIELD.search(n):
        return True
    # 当事者欄・署名欄（「借主　山田太郎」のような短い行）。文になっている長い行は本文として扱う
    if RE_PARTY_HEAD.search(n) and len(n) <= 30 and "。" not in n:
        return True
    if n.endswith(("殿", "様", "御中")) and len(n) <= 30:
        return True
    return False


def is_title(line: Line, page: PageText, doc_type: DocType | None, all_titles: tuple[str, ...]) -> bool:
    n = line.norm
    if page.index != 0 or not n or len(n) > TITLE_MAX_CHARS:
        return False
    if line.bbox[1] > page.height * 0.35:
        return False
    keys = doc_type.title_keywords if doc_type else all_titles
    return any(k in n for k in keys) or (bool(TITLE_TAIL.search(n)) and not RE_KANA.search(n[-3:]))


def is_body(line: Line) -> bool:
    n = line.norm
    if RE_CLAUSE.search(n):
        return True
    return len(n) >= BODY_MIN_CHARS and bool(RE_KANA.search(n))


def pick_lines(lines: list[Line], page: PageText, doc_type: DocType | None,
               all_titles: tuple[str, ...] = ()) -> list[Pick]:
    picks: dict[int, str] = {}

    def put(i: int, reason: str):
        picks.setdefault(i, reason)

    for i, line in enumerate(lines):
        if is_personal_field(line):
            continue
        n = line.norm
        if is_title(line, page, doc_type, all_titles):
            put(i, "表題")
        if RE_DATE.search(n):
            put(i, "日付")
        if RE_AMOUNT.search(n):
            put(i, "金額")
        if doc_type:
            for item in doc_type.items:
                if item.matches(n):
                    put(i, item.label)
                    # 見出しだけの短い行（「返済期日」「賃料」など）は、すぐ下の値の行も残す
                    if len(n) <= LABEL_MAX_CHARS and i + 1 < len(lines) and not is_personal_field(lines[i + 1]):
                        put(i + 1, item.label)
                    break
        if is_body(line):
            put(i, "本文")
    return [Pick(lines[i], r) for i, r in sorted(picks.items())]


def keep_rect(line: Line, page: PageText) -> Rect:
    """行の四角を少し広げる（上下は行の高さの2割。行のすき間が黒い縞にならないように）。"""
    h = max(line.height, 1.0)
    return clip(expand(line.bbox, 2.0, h * 0.2), page.width, page.height)
