"""自動の白抜き：どの行をAIに見せるかを、PCの中だけで決める（外には何も送らない）。

残す行
- 表題（どのページでも上のほうの短い行。何通かまとめたスキャンの2通目からの表題もで、書類の名前らしいもの）
- ページの上のほうのいちばん大きい字の行（ほかの行よりはっきり大きく、短く、表題らしい終わり方のもの。
  人名・屋号らしい語（辞書の固有名詞や辞書にない語）がある行、住所などの欄の行、印影らしい行は残さない。
  中の氏名などは白抜きの中で黒く塗る）
- 日付・金額のある行
- 本文の段落（条項・番号付きの項目、かなの混ざった長めの行）
- その書類の種類で必ず書かれる項目（data/doc_types.json）の行。見出しだけの短い行は次の行も残す
- 号証番号（甲第1号証など）の行

残さない行（手で囲めば白抜きにできる）
- 住所・電話・口座・生年月日などの欄、署名欄・当事者欄の短い行
  （ただし「住所」「口座」などの語が文の中に出てくるだけの本文の行は残す。
  欄の行の中の日付は、生年月日でなければその日付だけ残す）
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .doctypes import DocType
from .geometry import Rect, clip, expand, union_all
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
# 金額の部分全体（「金300万円」「¥418,440」「41万8440円」）。番号の有無を見るときに取り除く
RE_AMOUNT_SPAN = re.compile(r"[¥￥]\s*[\d,]+|金?[\d,]+(?:万[\d,]*)?(?:円|万円|千円)")
RE_CLAUSE = re.compile(r"^(?:第\d+条|第[" + _KANJI_NUM + r"]+条|\(\d+\)|（\d+）|\d+[.．、)]|[①-⑳]|[" + _KANJI_NUM + r"]+[、.．])")
RE_KANA = re.compile(r"[ぁ-ゖ]")
# 「〜表」（総括表・一覧表・計算表など）も表題。ただし「代表」「発表」「公表」で終わる行は表題でない
TITLE_TAIL = re.compile(r"(?:書|証|証書|契約|通知|明細|証明|目録|覚書|合意書|請書|報告|(?<![代発公])表)$")

# 個人の情報が書かれる欄。自動では残さない（白抜きの中で黒くし損ねても漏れないように）
RE_PERSONAL_FIELD = re.compile(
    r"住所|所在地|本店|居所|本籍|電話|TEL|Tel|FAX|Fax|ファクス|ファックス|携帯|メール|E-?mail|e-?mail|"
    r"口座|銀行|信用金庫|支店|生年月日|署名|記名|捺印|押印|㊞|\(印\)|（印）|マイナンバー|個人番号|免許証|保険証|"
    # 戸籍の欄（人の名前や場所が書かれる欄）。日付の欄（出生日・婚姻日・死亡日など）は残す
    # 「【養親の戸籍】」「【認知した子の氏名】」「【従前本籍】」のような、名前・本籍を書く【】の欄も当てる
    r"出生地|死亡地|届出人|【[^】]{0,10}(?:氏名|戸籍|本籍)】|【名】|【氏】|【父】|【母】|【養父】|【養母】|"
    r"【受理者】"
)
PARTY_ROLES = (
    "貸主", "借主", "売主", "買主", "賃貸人", "賃借人", "注文者", "請負人", "発注者", "受注者", "譲渡人", "譲受人",
    "保証人", "連帯保証人", "債権者", "債務者", "原告", "被告", "申立人", "相手方", "代表者", "代表取締役",
    "差出人", "受取人", "通知人", "被通知人", "甲", "乙", "丙", "丁", "氏名", "名称", "宛先", "殿", "様",
)
RE_PARTY_HEAD = re.compile(r"^[\(（【\[]?(?:" + "|".join(sorted(PARTY_ROLES, key=len, reverse=True)) + r")")
# 号証番号（甲第1号証・乙第3号証の2・甲A第1号証）。当事者欄の「甲」と取り違えないよう先に見る
RE_EXHIBIT = re.compile(r"[甲乙丙丁][A-ZＡ-Ｚ]?第\s*[\d" + _KANJI_NUM + r"]+\s*号証(?:の\s*[\d" + _KANJI_NUM + r"]+)?")
# 当事者の呼び名のすぐ後ろに助詞が来れば、欄ではなく文（「甲は、乙に対し」）
RE_ROLE_IN_SENTENCE = re.compile(
    r"^(?:" + "|".join(sorted(PARTY_ROLES, key=len, reverse=True)) + r")(?:は|が|に|の|を|と|及び|並びに|から|より|へ)")
# 生年月日らしい欄（この行の日付は残さない）
RE_BIRTH = re.compile(r"生年月日|誕生|生まれ|出生|\d日生|[元\d" + _KANJI_NUM + r"]日\s*生|年齢|年令|満\d+歳|\d+歳")
# 文の中に出てきても欄として黒のままにする語（身分証の番号・金融機関の名前は、文の中の黒塗りで拾い切れないため）
RE_KEEP_FIELD_IN_SENTENCE = re.compile(
    r"免許証|保険証|マイナンバー|個人番号|旅券|パスポート|在留カード|住民票コード|基礎年金番号|本籍|"
    r"銀行|信用金庫|信用組合|農協|労働金庫|ゆうちょ|支店|出張所")
# 欄の行の中で残してよい日付の見出し（すぐ前にこれがあるときだけ残す。生年月日は見出しがなくても多いため）
RE_DATE_LABEL = re.compile(
    r"(?:確認日|交付日|交付|発行日|作成日|契約日|締結日|届出日|受付日|申込日|日付|有効期限|期限|記入日)[:：]?$")
SENTENCE_MIN_KANA = 6

BODY_MIN_CHARS = 12
TITLE_MAX_CHARS = 25
# いちばん大きい字を表題とみるのは、ページの字のふつうの高さ（中央値）よりこれだけ大きいときだけ
LARGEST_RATIO = 1.3
LABEL_MAX_CHARS = 10


@dataclass
class Pick:
    line: Line
    reason: str


def _digits_outside_dates_and_amounts(n: str) -> bool:
    """日付・金額・条項番号を除いても、4桁以上の数字が残るか（番号らしいものがあるか）。"""
    rest = RE_DATE.sub("", n)
    rest = re.sub(r"\d{4}\s*年(?:\s*\d{1,2}\s*月|度)?", "", rest)  # 日のない年月・年度（2024年4月から）
    rest = RE_AMOUNT_SPAN.sub("", rest)
    return bool(re.search(r"\d{4,}", rest))


def is_sentence(n: str) -> bool:
    """欄ではなく文の行か（読点・句点があり、ひらがなが多い）。

    「乙及び丙は、住所、電話番号その他の届出事項に…」のように、欄の語が文の中に出てくるだけの行を
    欄と取り違えないために使う。文の中の氏名・住所・番号は、白抜きの中で黒く塗る（redact）。
    """
    return ("、" in n or "。" in n) and len(RE_KANA.findall(n)) >= SENTENCE_MIN_KANA


def is_personal_field(line: Line) -> bool:
    n = line.norm
    m = RE_PERSONAL_FIELD.search(n)
    if m:
        # 欄の語で始まる行や、生年月日の行は欄。文の途中に欄の語が出てくるだけなら本文
        if (m.start() == 0 or RE_BIRTH.search(n) or not is_sentence(n)
                or RE_KEEP_FIELD_IN_SENTENCE.search(n) or _digits_outside_dates_and_amounts(n)):
            return True
    # 当事者欄・署名欄（「借主　山田太郎」のような短い行）。文になっている行は本文として扱う
    if RE_PARTY_HEAD.search(n) and len(n) <= 30 and "。" not in n:
        if not (RE_ROLE_IN_SENTENCE.search(n) and is_sentence(n)):
            return True
    if n.endswith(("殿", "様", "御中")) and len(n) <= 30:
        return True
    return False


def is_title(line: Line, page: PageText, doc_type: DocType | None, all_titles: tuple[str, ...]) -> bool:
    """どのページでも、上35%の短い行で、表題の言葉があるか表題らしい終わり方（書・証・表など）をする行。

    1ページ目は、書類の種類が決まっていればその種類の表題の言葉で見る。2ページ目からは、何通かまとめた
    スキャンの2通目が別の種類のこともあるので、どの種類の表題の言葉でも見る（書類の種類は1ページ目で決まる）。
    どのページでも、人名・屋号らしい語（辞書の固有名詞、辞書にない語）のある行は表題にしない（中の名前が
    黒くならず見えてしまうため。辞書が読めなければ表題にしない）。2ページ目からは、表題の言葉で終わる行だけにし、
    読点・句点のある文の行も表題にしない（続きのページの本文・欄の見出し・署名欄を表題と取り違えない）。
    """
    n = line.norm
    if not n or len(n) > TITLE_MAX_CHARS:
        return False
    if line.bbox[1] > page.height * 0.35:
        return False
    tail = bool(TITLE_TAIL.search(n)) and not RE_KANA.search(n[-3:])
    if page.index == 0:
        keys = doc_type.title_keywords if doc_type else all_titles
        # 1ページ目も、人名・屋号らしい語のある行（「汐見商店請求書」）は表題にしない（2026-12-23 Opuさん「黒くします」）
        return (any(k in n for k in keys) or tail) and not _has_name_like_word(n)
    # 2ページ目から：表題の言葉で終わる行だけ（「振込先」「ご請求金額　5万円」のような欄の見出しは表題にしない）
    if "、" in n or "。" in n:
        return False
    keys = tuple(all_titles) + (doc_type.title_keywords if doc_type else ())
    if not (any(n.endswith(k) for k in keys) or tail):
        return False
    # 続きのページの上のほうには署名欄や表の行がある。「鷺沼里美　連帯保証人」「汐見商店　振込」のように
    # 名前が前にあり表題の言葉で終わる行を表題にしない（中の名前は黒くならないため）。辞書が読めなければ黒のまま
    return not _has_name_like_word(n)


def is_named_title(line: Line, page: PageText, doc_type: DocType | None, all_titles: tuple[str, ...]) -> bool:
    """表題の形（上35%の短い行で、表題の言葉があるか表題らしい終わり方をする）なのに、人名・屋号らしい語が
    あるので表題にしない行（「汐見商店解雇予告通知書」）。書類の項目の決まりでも残さない（名前が見えるため）。"""
    n = line.norm
    if not n or len(n) > TITLE_MAX_CHARS or line.bbox[1] > page.height * 0.35:
        return False
    keys = tuple(all_titles) + (doc_type.title_keywords if doc_type else ())
    shaped = any(k in n for k in keys) or (bool(TITLE_TAIL.search(n)) and not RE_KANA.search(n[-3:]))
    return shaped and _has_name_like_word(n)


def _char_height(line: Line) -> float:
    hs = sorted(b[3] - b[1] for b in line.char_boxes) or [line.height]
    return hs[len(hs) // 2]


# 表題らしい終わり方（いちばん大きい字を表題とみるとき。is_title の TITLE_TAIL より広い）
RE_TITLE_LIKE_TAIL = re.compile(
    r"(?:書|証|票|簿|(?<![代発公])表|録|状|届|帳|明細|通知|案内|知らせ|報告|一覧|目録|カード|契約|証明|記録|メモ|"
    r"お願い|ご挨拶|ご連絡|お詫び)$")


def _title_like(n: str) -> bool:
    """いちばん大きい字の行が表題らしいか。表題らしい終わり方（書・証・届・案内・知らせなど）をし、
    人名・屋号らしい語（辞書の固有名詞、辞書にない語）がないこと。辞書が読めなければ表題とみない（黒のまま）。
    ひらがなだけでは表題とみない（「みどり商店」「やまだたろう」のような屋号・名前が辞書で拾えないため）。"""
    if not RE_TITLE_LIKE_TAIL.search(n):
        return False
    return not _has_name_like_word(n)


def _has_name_like_word(n: str) -> bool:
    """人名・屋号らしい語（辞書の固有名詞、辞書にない語。数詞は除く）があるか。辞書が読めなければ、あるとみる。"""
    try:
        from .detect import _sudachi

        tok = _sudachi()
    except Exception:
        return True
    for m in tok.tokenize(n):
        pos = m.part_of_speech()
        if pos[1] == "固有名詞" or (m.is_oov() and pos[1] != "数詞"):
            return True
    return False


def largest_text_lines(lines: list[Line], page: PageText) -> set[int]:
    """ページの上のほう（上35%）で、字がいちばん大きい行（の番号）。ほかの行よりはっきり大きく、短く、
    表題らしい行だけ（_title_like）。

    文字の層で表題の言葉が拾えない書類（「ご案内」など一覧にない名前）でも表題を残すため。
    大きさが同じくらいなら（はっきり大きくなければ）何も返さない。大きく書いた名前や屋号は残さない。
    """
    if len(lines) < 2:
        return set()
    hs = [_char_height(ln) for ln in lines]
    top = max(hs)
    usual = sorted(hs)[len(hs) // 2]
    if usual <= 0 or top < usual * LARGEST_RATIO:
        return set()
    return {i for i, (ln, h) in enumerate(zip(lines, hs))
            if h >= top * 0.9 and 3 <= len(ln.norm) <= TITLE_MAX_CHARS and ln.bbox[1] <= page.height * 0.35
            and not _looks_like_seal(ln, lines) and _title_like(ln.norm)}


# 字間のあいた表題（「領　収　書」）。OCRは字の間が広いと1字ずつ別の行に読むので、つないで表題か確かめる
SPACED_MAX_CHARS = 2  # 1つの行が2字までなら、字間のあいた表題の1字とみる
SPACED_MAX_GAP = 5.0  # 字の間は字の高さの5倍まで
SPACED_HEIGHT_RATIO = 0.75  # 字の高さがこの割合より違えば別の字
SPACED_CENTER_TOL = 0.3  # 縦の真ん中のずれは字の高さの3割まで


def _same_row(a: Line, b: Line) -> bool:
    ha, hb = _char_height(a), _char_height(b)
    if min(ha, hb) <= 0 or min(ha, hb) < max(ha, hb) * SPACED_HEIGHT_RATIO:
        return False
    ca, cb = (a.bbox[1] + a.bbox[3]) / 2, (b.bbox[1] + b.bbox[3]) / 2
    return abs(ca - cb) <= max(ha, hb) * SPACED_CENTER_TOL


def spaced_title_groups(lines: list[Line], page: PageText) -> list[list[int]]:
    """ページの上のほう（上35%）で、同じ高さに同じ大きさで並ぶ1〜2字の行のまとまりのうち、
    つなぐと表題になるもの（行の番号を左から順に）。

    つないだ字が表題らしい終わり方（書・証・表など）をし、人名・屋号らしい語がなく（_title_like）、
    欄の見出し（「氏　名」「住　所」）でないときだけ。名前を字間をあけて書いたものは表題にしない。
    同じ高さにほかの長い行が挟まっていたら、そこで切る。
    """
    limit = page.height * 0.35
    short = [i for i, ln in enumerate(lines)
             if 1 <= len(ln.norm) <= SPACED_MAX_CHARS and ln.bbox[1] <= limit]
    used: set[int] = set()
    out: list[list[int]] = []
    for i in short:
        if i in used:
            continue
        row = sorted((j for j in range(len(lines)) if _same_row(lines[i], lines[j])),
                     key=lambda j: lines[j].bbox[0])
        group: list[int] = []
        for j in row:
            ln = lines[j]
            if j in used or len(ln.norm) > SPACED_MAX_CHARS or ln.bbox[1] > limit:
                if len(group) >= 2:
                    out.append(group)
                group = []
                continue
            if group:
                prev = lines[group[-1]]
                gap = ln.bbox[0] - prev.bbox[2]
                if gap < 0 or gap > SPACED_MAX_GAP * max(_char_height(prev), _char_height(ln)):
                    if len(group) >= 2:
                        out.append(group)
                    group = []
            group.append(j)
        if len(group) >= 2:
            out.append(group)
        for g in out:
            used.update(g)
        used.add(i)
    return [g for g in out if _spaced_title_ok(lines, g)]


def _spaced_title_ok(lines: list[Line], group: list[int]) -> bool:
    joined = "".join(lines[i].norm for i in group)
    if not 2 <= len(joined) <= TITLE_MAX_CHARS:
        return False
    if RE_PERSONAL_FIELD.search(joined) or RE_PARTY_HEAD.search(joined) or RE_SEAL.search(joined):
        return False
    return _title_like(joined)


def spaced_titles(lines: list[Line], page: PageText) -> list[str]:
    """字間のあいた表題をつないだ文字（書類の種類を当てるのに使う）。"""
    return ["".join(lines[i].norm for i in g) for g in spaced_title_groups(lines, page)]


RE_SEAL = re.compile(r"(?:之印|印|㊞)$")


def _looks_like_seal(line: Line, lines: list[Line]) -> bool:
    """印影（角印・丸印）をOCRで読んだらしい行か。印は字が大きく、四角か縦長にまとまるので、表題と取り違えやすい。

    横書きの表題は横に長い（幅が高さの1.5倍以上）。それより四角い行、「〜之印」で終わる行、
    ほかの行と重なる行（OCRが印の字を重なった何行かに読む）は表題とみない。
    """
    x0, y0, x1, y1 = line.bbox
    if (x1 - x0) < (y1 - y0) * 1.5 or RE_SEAL.search(line.norm):
        return True
    for other in lines:
        if other is line:
            continue
        a0, b0, a1, b1 = other.bbox
        dx = min(x1, a1) - max(x0, a0)
        dy = min(y1, b1) - max(y0, b0)
        if dx > 0 and dy > (y1 - y0) * 0.2:
            return True
    return False


def is_body(line: Line) -> bool:
    n = line.norm
    if RE_CLAUSE.search(n):
        return True
    return len(n) >= BODY_MIN_CHARS and bool(RE_KANA.search(n))


def pick_lines(lines: list[Line], page: PageText, doc_type: DocType | None,
               all_titles: tuple[str, ...] = ()) -> list[Pick]:
    picks: dict[int, str] = {}
    largest = largest_text_lines(lines, page)
    spaced = {i for g in spaced_title_groups(lines, page) for i in g}

    def put(i: int, reason: str):
        picks.setdefault(i, reason)

    for i, line in enumerate(lines):
        n = line.norm
        if RE_EXHIBIT.fullmatch(n.strip("()（）【】[]")):
            put(i, "号証番号")
            continue
        if is_personal_field(line):
            continue
        if is_title(line, page, doc_type, all_titles):
            put(i, "表題")
        elif i in largest:
            put(i, "表題（いちばん大きい字）")
        elif i in spaced:
            put(i, "表題（字間のあいた字）")
        if RE_DATE.search(n):
            put(i, "日付")
        if RE_AMOUNT.search(n):
            put(i, "金額")
        if doc_type and not is_named_title(line, page, doc_type, all_titles):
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


def _norm_map(line: Line, page: PageText) -> tuple[str, list[Rect]]:
    """line.norm と同じ形の文字列と、その1字ずつの四角。"""
    out: list[str] = []
    boxes: list[Rect] = []
    for c in page.chars[line.start:line.end]:
        if c.bbox is None or not c.text.strip():
            continue
        for ch in unicodedata.normalize("NFKC", c.text):
            if ch.strip():
                out.append(ch)
                boxes.append(c.bbox)
    return "".join(out), boxes


def field_date_rects(line: Line, page: PageText) -> list[Rect]:
    """欄の行（白く残さない行）の中で、「確認日」「交付日」などの見出しのすぐ後ろの日付だけの四角。

    見出しのない日付は残さない（当事者欄の名前の横の日付は、生年月日のことが多いため）。
    生年月日らしい語のある行は何も返さない。
    """
    n, char_boxes = _norm_map(line, page)
    if RE_BIRTH.search(n) or not char_boxes:
        return []
    out: list[Rect] = []
    for m in RE_DATE.finditer(n):
        if m.end() < len(n) and n[m.end()] == "生":
            continue
        if not RE_DATE_LABEL.search(n[max(0, m.start() - 8):m.start()]):
            continue
        r = union_all(char_boxes[m.start():m.end()])
        h = max(r[3] - r[1], 1.0)
        out.append(clip(expand(r, 1.0, h * 0.2), page.width, page.height))
    return out


def keep_rect(line: Line, page: PageText) -> Rect:
    """行の四角を少し広げる（上下は行の高さの2割。行のすき間が黒い縞にならないように）。"""
    h = max(line.height, 1.0)
    return clip(expand(line.bbox, 2.0, h * 0.2), page.width, page.height)
