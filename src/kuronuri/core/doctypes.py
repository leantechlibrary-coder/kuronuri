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


def classify(head_text: str, catalog: Catalog | None = None, case_id: str | None = None) -> DocType | None:
    """1ページ目の上のほうの文字から書類の種類を当てる。長い言葉で当たったものを優先する。

    case_id があれば、その事件類型によく出る書類を先に見る。
    """
    catalog = catalog or load()
    text = _norm(head_text)
    order = list(catalog.doc_types)
    case = catalog.case(case_id)
    if case:
        order.sort(key=lambda d: d.id not in case.documents)
    best: tuple[int, int, DocType] | None = None
    for rank, d in enumerate(order):
        for k in d.title_keywords:
            pos = text.find(k)
            if pos < 0:
                continue
            score = (len(k) * 10 - min(pos, 9), -rank)
            if best is None or score > best[:2]:
                best = (score[0], score[1], d)
    return best[2] if best else None
