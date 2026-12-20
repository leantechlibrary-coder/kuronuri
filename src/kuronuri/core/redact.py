"""白抜きの中で黒く塗る所（氏名・住所・電話番号など）を、シンtokumeiと同じ見つけ方で探す。"""

from __future__ import annotations

import re

from .detect import _NAME_STOP, Detector, Hit, _looks_like_name, _sudachi
from .geometry import Rect, clip, expand, union_all
from .namesplit import default_splitter
from .pdf_text import PageText
from .table import KIND_PERSON, KIND_SEI, ReplacementTable, TableError

KIND_WORD = "その他"
KIND_SHOP = "屋号"

_KANJI = r"一-鿿々〆ヶ"
_WORD_CH = "[" + _KANJI + r"ァ-ヺー]"
# 屋号の頭に付く業種の語の終わりの字（居酒屋・食堂・商店・酒場など）
_SHOP_MARK = "屋店亭堂庵館舎房園処場荘"
# 屋号の頭に付くカタカナの業種の語
_SHOP_PREFIX_KANA = ("スナック", "カフェ", "バー", "サロン", "クリニック", "ベーカリー", "ショップ", "ストア")
# 肩書き・役割のすぐ後ろの名前（「担当の柚木まで」「店長田中に」）
_ROLES = ("担当者", "担当", "窓口", "店長", "社長", "代表者", "代表", "部長", "課長", "係長", "主任", "所長",
          "院長", "会長", "専務", "常務", "支配人", "工場長", "支店長", "営業")
RE_ROLE_NAME = re.compile(
    "(?:" + "|".join(_ROLES) + r")(?:の|は|が|:|：)?\s*([" + _KANJI + r"]{1,4}|[ァ-ヺー]{2,8})"
    r"(?=まで|に|へ|が|は|から|より|様|さん|氏|宛|と|を|も|で|、|。|\)|）|\s|$)")
# 当事者欄・署名欄の呼び名（「通知人汐見篤志」「被通知人鷺沼康平殿」）。ここの名前は、氏をほかの所で探す元にだけ使う
_PARTY_ROLES = ("貸主", "借主", "売主", "買主", "賃貸人", "賃借人", "注文者", "請負人", "発注者", "受注者", "譲渡人",
                "譲受人", "連帯保証人", "保証人", "債権者", "債務者", "原告", "被告", "申立人", "相手方", "代表者",
                "代表取締役", "代表", "差出人", "受取人", "被通知人", "通知人", "氏名", "名義人", "確認者", "担当者", "担当")
RE_PARTY_NAME = re.compile(
    "(?:" + "|".join(sorted(_PARTY_ROLES, key=len, reverse=True)) + r")\s*[:：]?\s*([" + _KANJI + r"]{1,4}(?:[ 　]?(?!殿|様|宛|御中)[" + _KANJI + r"]{1,4})?)"
    r"(?=殿|様|宛|御中|\s|$|㊞|\(印\)|（印）)")
MIN_SURNAME = 2  # これより短い氏（漢字1字）は、ほかの所まで探すと普通の語に当たりすぎる
MIN_READING = 3  # 氏の読み（かな）はこの字数から探す


def _hira(kata: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in kata)


def _spaced(word: str) -> str:
    """字と字のあいだに空白・改行が入っていても当たる形（行をまたぐ「居酒屋さぎぬ／ま」）。"""
    return r"\s*".join(map(re.escape, word))


def make_detector(must_hide: list[str] | None = None) -> Detector:
    """must_hide：必ず黒くする語（実名など。保存しない）。"""
    table = ReplacementTable(case_name="kuronuri")
    for w in must_hide or []:
        w = w.strip()
        if not w:
            continue
        try:
            table.add_entry(w, KIND_WORD)
        except TableError:
            table.add_entry(w, KIND_PERSON)
    return Detector(table)


def hit_rects(page: PageText, hits: list[Hit]) -> list[tuple[Rect, str]]:
    """見つけた語を、行ごとの四角にする（2行にまたがる語は行ごとに分ける）。"""
    out: list[tuple[Rect, str]] = []
    for h in hits:
        seg: list[Rect] = []
        for c in page.chars[h.start:h.end]:
            if c.bbox is None:
                if seg:
                    out.append((union_all(seg), h.kind))
                seg = []
            elif c.text.strip():
                seg.append(c.bbox)
        if seg:
            out.append((union_all(seg), h.kind))
    return [(clip(expand(r, 1.5), page.width, page.height), k) for r, k in out]


def find_blacks(page: PageText, detector: Detector) -> list[tuple[Rect, str]]:
    text = page.text
    if not text.strip():
        return []
    return hit_rects(page, detector.detect(text))


def _surname(name: str, tok) -> str | None:
    """氏名から氏を取る。空白で分かれていればそこで、なければ辞書で分ける。

    辞書が氏と名にきちんと分けられないとき（「鷺沼」が地名と読まれるなど）は、頭の固有名詞を氏とみる。
    """
    name = re.sub(r"\s+", " ", name).strip()
    sp = default_splitter().split(name)
    if sp:
        return sp[0]
    compact = name.replace(" ", "")
    if len(compact) < MIN_SURNAME:
        return None
    ms = list(tok.tokenize(compact))
    if len(ms) == 1 and ms[0].part_of_speech()[2:4] == ("人名", "姓"):
        return compact  # 氏だけ（「確認者　汐見」）
    if len(compact) >= 3 and len(ms) >= 2 and len(ms[0].surface()) >= MIN_SURNAME \
            and ms[0].part_of_speech()[1] == "固有名詞":
        return ms[0].surface()
    return None


def surnames_of(hits: list[Hit], texts: list[str] = (), tok=None) -> set[str]:
    """見つけた人名と当事者欄の名前から、文書のほかの所でも探す氏と、その読み（ひらがな・カタカナ）を取る。

    人名の辞書が読めなければ DictionaryError（黙って探さずに済ませると名前が漏れるため）。
    """
    tok = tok or _sudachi()
    names: list[tuple[str, str]] = [(h.text, h.kind) for h in hits if h.kind in (KIND_PERSON, KIND_SEI)]
    for t in texts:
        for m in RE_PARTY_NAME.finditer(t):
            if _looks_like_name("".join(m.group(1).split()), tok):
                names.append((m.group(1), KIND_PERSON))
    out: set[str] = set()
    for text, kind in names:
        sei = "".join(text.split()) if kind == KIND_SEI else _surname(text, tok)
        if not sei or len(sei) < MIN_SURNAME or sei in _NAME_STOP or not re.fullmatch(_WORD_CH + "+", sei):
            continue
        out.add(sei)
        if re.search("[" + _KANJI + "]", sei):
            reading = "".join(m.reading_form() for m in tok.tokenize(sei))
            if len(reading) >= MIN_READING and re.fullmatch("[ァ-ヺー]+", reading):
                out.add(reading)
                out.add(_hira(reading))
    return out


def _grow(text: str, a: int, b: int) -> tuple[int, int, bool]:
    """氏の当たりを屋号の形まで広げる。

    - 後ろに続く漢字・カタカナ（汐見＋酒販、鷺沼＋里美）。業種の字で終われば屋号（さぎぬま酒店）
    - 前に業種の語があればそこまで（居酒屋＋さぎぬま、スナック＋さぎぬま。行の変わり目をはさんでもよい）
    - 「」の中なら、かぎかっこの中全体（飲食店「居酒屋さぎぬま」）
    3つ目の値は、業種の語やかぎかっこまで広げたか（屋号とみたか）。
    """
    n = len(text)
    shop = False
    b0 = b
    while b < n and b - a < 16 and re.match(_WORD_CH, text[b]):
        b += 1
    if b > b0 and text[b - 1] in _SHOP_MARK:
        shop = True
    k = a
    while k > 0 and a - k < 3 and text[k - 1].isspace():
        k -= 1
    j = k
    while j > 0 and k - j < 6 and re.match(_WORD_CH, text[j - 1]):
        j -= 1
    if j < k and (text[k - 1] in _SHOP_MARK or text[j:k].endswith(_SHOP_PREFIX_KANA)):
        a, shop = j, True
    lo = text.rfind("「", max(0, a - 20), a)
    if lo >= 0 and "」" not in text[lo:a]:
        hi = text.find("」", b, b + 20)
        if hi >= 0 and "「" not in text[b:hi]:
            a, b, shop = lo + 1, hi, True
    return a, b, shop


def _kana_ok(text: str, a: int, b: int, w: str, shop: bool) -> bool:
    """氏の読み（かな）の当たりが、ふつうの語の一部（おいしい・いまいち・ながい期間）でないか。

    ひらがなの読みは、屋号の形（業種の語の後ろ・かぎかっこの中）か、さん・様などが続くときだけ。
    カタカナの読みは、前後が別のカタカナにつながっていないとき（後ろに名が続くのはよい）。
    """
    if re.fullmatch("[ぁ-ゖ]+", w):
        return shop or bool(re.match(r"\s*(?:さん|様|さま|氏|ちゃん|くん)", text[b:]))
    if re.fullmatch("[ァ-ヺー]+", w):
        return shop or not (a > 0 and re.match("[ァ-ヺー]", text[a - 1]))
    return True


def spread_names(text: str, words: set[str]) -> list[Hit]:
    """同じ文書で見つけた人の氏（とその読み）が出てくる所を、屋号の形も含めて探す。"""
    out: list[Hit] = []
    for w in sorted(words, key=len, reverse=True):
        for m in re.finditer(_spaced(w), text):
            a, b, shop = _grow(text, m.start(), m.end())
            if not _kana_ok(text, m.start(), m.end(), w, shop):
                continue
            out.append(Hit(a, b, text[a:b], KIND_SHOP if shop else KIND_PERSON, "spread"))
    return out


def role_names(text: str, tok=None) -> list[Hit]:
    """「担当の柚木まで」のような、肩書き・役割のすぐ後ろの名前（姓だけでも）。"""
    tok = tok or _sudachi()
    out: list[Hit] = []
    for m in RE_ROLE_NAME.finditer(text):
        word = m.group(1)
        if word in _NAME_STOP:
            continue
        if _looks_like_name(word, tok):
            out.append(Hit(m.start(1), m.end(1), word, KIND_PERSON, "role"))
    return out


def find_blacks_doc(pages: list[PageText], detector: Detector) -> list[list[tuple[Rect, str]]]:
    """文書全体で黒く塗る所をページごとに返す。

    1. ページごとにシンtokumeiと同じ見つけ方（Detector）で探す。
    2. 肩書き・役割のすぐ後ろの名前（担当の柚木）を足す。
    3. 1と2で見つけた人の氏とその読みが、文書のほかの所に出てくれば、そこも黒くする
       （本文中の屋号「汐見酒販」「居酒屋さぎぬま」や、姓だけの呼び方）。
    """
    if not any(p.text.strip() for p in pages):
        return [[] for _ in pages]
    tok = _sudachi()  # 読めなければ DictionaryError で止める（黙って探さないと名前が漏れる）
    per_page: list[list[Hit]] = []
    for page in pages:
        text = page.text
        per_page.append((detector.detect(text) + role_names(text, tok)) if text.strip() else [])
    words = surnames_of([h for hits in per_page for h in hits], [p.text for p in pages], tok)
    out: list[list[tuple[Rect, str]]] = []
    for page, hits in zip(pages, per_page):
        if words and page.text.strip():
            hits = hits + spread_names(page.text, words)
        out.append(hit_rects(page, hits))
    return out
