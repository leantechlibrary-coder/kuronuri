"""白抜きの中で黒く塗る所（氏名・住所・電話番号など）を、シンtokumeiと同じ見つけ方で探す。"""

from __future__ import annotations

from .detect import Detector, Hit
from .geometry import Rect, clip, expand, union_all
from .pdf_text import PageText
from .table import KIND_PERSON, ReplacementTable, TableError

KIND_WORD = "その他"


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
