"""四角（x0, y0, x1, y1。PDFのポイント、ページを見たままの向き）の計算。"""

from __future__ import annotations

Rect = tuple[float, float, float, float]


def union(a: Rect, b: Rect) -> Rect:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def union_all(rects) -> Rect | None:
    out = None
    for r in rects:
        out = r if out is None else union(out, r)
    return out


def expand(r: Rect, dx: float, dy: float | None = None) -> Rect:
    dy = dx if dy is None else dy
    return (r[0] - dx, r[1] - dy, r[2] + dx, r[3] + dy)


def clip(r: Rect, width: float, height: float) -> Rect:
    return (max(0.0, r[0]), max(0.0, r[1]), min(width, r[2]), min(height, r[3]))


def intersects(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def normalize(r: Rect) -> Rect:
    return (min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3]))


def area(r: Rect) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])
