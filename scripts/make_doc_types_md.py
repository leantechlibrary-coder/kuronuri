"""data/doc_types.json から docs/doc_types.md（人が読む一覧）を作る。JSONを直したら回し直す。"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    data = json.loads((ROOT / "src/kuronuri/data/doc_types.json").read_text(encoding="utf-8"))
    src = data["sources"]
    docs = {d["id"]: d for d in data["doc_types"]}
    out = ["# 書類の種類ごとの「必ず書かれる項目」", "",
           "自動の白抜きが読む data/doc_types.json を人が読める形にしたもの。scripts/make_doc_types_md.py で作る。", "",
           "## 事件類型", ""]
    for c in data["case_types"]:
        names = "、".join(docs[i]["name"] for i in c["documents"])
        note = f"（{c['book']}）" if c.get("book") else ""
        out.append(f"- **{c['name']}**{note}: {names}")
    out += ["", "## 書類と項目", ""]
    for d in data["doc_types"]:
        out.append(f"### {d['name']}")
        out.append("")
        out.append("表題の手がかり: " + "、".join(d["title_keywords"]))
        out.append("")
        for it in d["items"]:
            out.append(f"- {it['label']}")
        refs = [src[s]["url"] for s in d.get("sources", []) if s in src]
        if refs:
            out.append("")
            out.append("出典: " + " ／ ".join(refs))
        out.append("")
    out += ["## 出典一覧", ""]
    for k, v in src.items():
        out.append(f"- {v.get('title', k)}: {v['url']}")
    (ROOT / "docs/doc_types.md").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
