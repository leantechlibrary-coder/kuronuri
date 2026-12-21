"""ビルドしたアプリが動くかの確かめ（kuronuri.exe --selftest 入力.pdf 出力.pdf 結果.json）。

画面は出さない。OCRのモデルがそろっていることを必ず確かめ（なければ失敗）、
入力を読み、自動で白抜きを決め、画像のPDFに書き出して、結果を JSON に書く。
GitHub Actions のビルドで、配る形のアプリ（PyInstaller）に部品・辞書・モデルが入っているかを見るために使う。
窓のアプリでは標準出力がないので、結果はファイルにだけ書く。
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path


def run(src: Path, dest: Path, ocr_engine=None) -> dict:
    """読み込み → 自動の白抜き → 書き出し。問題があれば problems に入れ、ok を False にする。"""
    from .core import document, export

    pdf = document.open_document(Path(src), ocr_engine=ocr_engine)
    a = document.analyze(pdf)
    export.export_pdf(Path(src), a.plans, Path(dest))
    pages, problems = [], []
    for plan in a.plans:
        page = pdf.pages[plan.index]
        keeps, blacks = len(plan.keeps), len(plan.blacks)
        pages.append({"index": plan.index, "source": page.source, "chars": len(page.chars),
                      "keeps": keeps, "blacks": blacks, "notes": list(plan.notes)})
        if page.source == "none":
            problems.append(f"{plan.index + 1}ページ目: OCRが使えず読めませんでした")
        elif not page.chars:
            problems.append(f"{plan.index + 1}ページ目: 文字を読めませんでした")
        if keeps == 0:
            problems.append(f"{plan.index + 1}ページ目: 自動で白く残す所がありません")
        if blacks == 0:
            problems.append(f"{plan.index + 1}ページ目: 白い所の中の黒塗り（氏名など）がありません")
    return {"ok": not problems, "problems": problems,
            "doc_type": a.doc_type.name if a.doc_type else None, "pages": pages}


def main(argv: list[str], models_dir: Path | None = None) -> int:
    if len(argv) != 3:
        raise SystemExit("使い方: kuronuri --selftest 入力.pdf 出力.pdf 結果.json")
    src, dest, report_path = (Path(a) for a in argv)
    try:
        from .core.ocr_engine import ModelsNotReady, OcrEngine, check_models, default_models_dir

        mdir = Path(models_dir) if models_dir else default_models_dir()
        try:
            check_models(mdir)
        except ModelsNotReady as e:
            report = {"ok": False, "problems": [f"OCRのモデルがそろっていません: {e}"], "models_dir": str(mdir)}
        else:
            report = run(src, dest, OcrEngine(models_dir=mdir))
            report["models_dir"] = str(mdir)
    except Exception as e:  # 何で落ちたかを結果に残す（窓のアプリでは標準エラーが見えない）
        report = {"ok": False, "problems": [f"{type(e).__name__}: {e}"], "traceback": traceback.format_exc()}
    report["frozen"] = bool(getattr(sys, "frozen", False))
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if report["ok"] else 1
