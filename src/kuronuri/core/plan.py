"""ページごとの「白抜き」と「黒塗り」の一覧。

- 白抜き（Keep）：AIに見せる所。ここ以外はすべて黒くなる。
- 黒塗り（Black）：白抜きの中でも黒くする所（氏名・住所・電話番号など）。白抜きより強い。
どちらも source が auto（自動）か manual（手）。手で付けたものは自動の選び直しで消えない。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .geometry import Rect

AUTO = "auto"
MANUAL = "manual"


@dataclass
class Box:
    rect: Rect
    source: str  # AUTO / MANUAL
    reason: str = ""
    # 手で幅を変えても、これより狭くしない四角（自動の黒塗りを手で直したとき、元の黒塗りを入れる）
    min_rect: Rect | None = None


@dataclass
class PagePlan:
    index: int
    width: float
    height: float
    keeps: list[Box] = field(default_factory=list)
    blacks: list[Box] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # 見たほうがよい理由

    def manual_keeps(self) -> list[Box]:
        return [b for b in self.keeps if b.source == MANUAL]

    def manual_blacks(self) -> list[Box]:
        return [b for b in self.blacks if b.source == MANUAL]

    def replace_auto(self, keeps: list[Box], blacks: list[Box]) -> None:
        self.keeps = [b for b in self.keeps if b.source == MANUAL] + keeps
        self.blacks = [b for b in self.blacks if b.source == MANUAL] + blacks
