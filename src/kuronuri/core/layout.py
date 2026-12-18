"""ページの文字（pdf_text の Char）を行にまとめる。"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from .geometry import Rect, union_all
from .pdf_text import PageText


@dataclass
class Line:
    index: int
    start: int  # PageText.chars の中の位置（含む）
    end: int  # （含まない）
    text: str
    bbox: Rect
    char_boxes: list[Rect] = field(default_factory=list)

    @property
    def norm(self) -> str:
        """全角半角をそろえ、空白を除いた形（決まりに当てる用）。"""
        return "".join(unicodedata.normalize("NFKC", self.text).split())

    @property
    def height(self) -> float:
        return self.bbox[3] - self.bbox[1]


def lines_of(page: PageText) -> list[Line]:
    """改行（bbox が None の Char）で区切って行にする。目に見える字のない行は捨てる。"""
    out: list[Line] = []
    start = 0
    chars = page.chars

    def flush(a: int, b: int):
        seg = chars[a:b]
        boxes = [c.bbox for c in seg if c.bbox is not None and c.text.strip()]
        text = "".join(c.text for c in seg)
        if not boxes or not text.strip():
            return
        out.append(Line(len(out), a, b, text, union_all(boxes), boxes))

    for i, c in enumerate(chars):
        if c.bbox is None:
            flush(start, i)
            start = i + 1
    flush(start, len(chars))
    return out
