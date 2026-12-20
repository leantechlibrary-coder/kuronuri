"""事件類型と書類の種類の一覧（data/doc_types.json）を読む。"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources


@dataclass(frozen=True)
class Item:
    label: str
    patterns: tuple[re.Pattern, ...]

    def matches(self, norm_text: str) -> bool:
        return any(p.search(norm_text) for p in self.patterns)


@dataclass(frozen=True)
class DocType:
    id: str
    name: str
    title_keywords: tuple[str, ...]
    items: tuple[Item, ...]
    sources: tuple[str, ...]


@dataclass(frozen=True)
class CaseType:
    id: str
    name: str
    book: str
    documents: tuple[str, ...]
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Catalog:
    case_types: tuple[CaseType, ...]
    doc_types: tuple[DocType, ...]
    sources: dict

    def doc(self, doc_id: str | None) -> DocType | None:
        return next((d for d in self.doc_types if d.id == doc_id), None)

    def case(self, case_id: str | None) -> CaseType | None:
        return next((c for c in self.case_types if c.id == case_id), None)


def _norm(s: str) -> str:
    return "".join(unicodedata.normalize("NFKC", s).split())


def parse(data: dict) -> Catalog:
    docs = []
    for d in data["doc_types"]:
        items = tuple(
            Item(it["label"], tuple(re.compile(_norm(k)) for k in it["keywords"])) for it in d["items"]
        )
        docs.append(DocType(d["id"], d["name"], tuple(_norm(k) for k in d["title_keywords"]), items,
                            tuple(d.get("sources", []))))
    ids = {d.id for d in docs}
    cases = []
    for c in data["case_types"]:
        unknown = [x for x in c["documents"] if x not in ids]
        if unknown:
            raise ValueError(f"事件類型 {c['id']} に知らない書類があります: {unknown}")
        cases.append(CaseType(c["id"], c["name"], c["book"], tuple(c["documents"]), tuple(c.get("sources", []))))
    return Catalog(tuple(cases), tuple(docs), dict(data.get("sources", {})))


@lru_cache(maxsize=1)
def load() -> Catalog:
    raw = resources.files("kuronuri").joinpath("data/doc_types.json").read_text(encoding="utf-8")
    return parse(json.loads(raw))


TITLE_LINE_BONUS = 1000


def classify(head_text: str, catalog: Catalog | None = None, case_id: str | None = None,
             body_text: str = "") -> DocType | None:
    """1ページ目の上のほうの文字から書類の種類を当てる。

    表題の行（言葉がその行の半分以上を占める短い行）で当たったものを一番に、次に長い言葉で
    当たったものを優先する（領収書の但し書きの「金銭消費貸借」より、表題の「領収書」を取る）。
    同じ長さの言葉で当たった種類が二つ以上あるとき（「請求書」は請求書にも催告書にもある）は、
    body_text（1ページ目の文字）に、その種類の必ず書かれる項目がいくつ当たるかで決める。
    それも同じなら、case_id の事件類型によく出る書類を先にする。
    """
    catalog = catalog or load()
    lines = [ln for ln in (_norm(x) for x in head_text.splitlines()) if ln] or [_norm(head_text)]
    body = _norm(body_text)
    case = catalog.case(case_id)
    in_case = set(case.documents) if case else set()
    scored: list[tuple[int, DocType]] = []
    for d in catalog.doc_types:
        best = None
        for li, ln in enumerate(lines):
            for k in d.title_keywords:
                if k not in ln:
                    continue
                s = len(k) * 10 - min(li, 9)
                if len(k) * 2 >= len(ln):
                    s += TITLE_LINE_BONUS
                best = s if best is None else max(best, s)
        if best is not None:
            scored.append((best, d))
    if not scored:
        return None
    top = max(s for s, _ in scored)
    tied = [d for s, d in scored if s == top]

    def items_hit(d: DocType) -> int:
        return sum(1 for it in d.items if it.matches(body)) if body else 0

    # 項目の当たりの数 → 事件類型に入っているか → 一覧の順
    order = {d.id: i for i, d in enumerate(catalog.doc_types)}
    tied.sort(key=lambda d: (-items_hit(d), d.id not in in_case, order[d.id]))
    return tied[0]
