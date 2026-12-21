"""ビルドしたアプリが動くかの確かめ（kuronuri.exe --selftest 入力.pdf 出力.pdf 結果.json [見本の種類]）。

画面は出さないが、画面の部品（PyQt6 と kuronuri の画面）が読み込めて窓を作れることも確かめる。
OCRのモデルがそろっていることを必ず確かめ（なければ失敗）、入力を読み、自動で白抜きを決め、
画像のPDFに書き出して、結果を JSON に書く。見本の種類（loan-scan / loan-text）を渡すと、
架空の借用書（scripts/make_samples.py）として、書類の種類・読めた文字・名前が黒く塗られたかまで確かめる。
GitHub Actions のビルドで、配る形のアプリ（PyInstaller）に部品・辞書・モデルが入っているかを見るために使う。
窓のアプリでは標準出力がないので、結果はファイルにだけ書く。
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

# 見本（scripts/make_samples.py の架空の借用書）で確かめること
SAMPLES = {
    "loan-scan": {"source": "ocr", "doc_type": "借用書", "texts": ["借用書", "令和6年4月1日"],
                  "names": ["山田太郎", "佐藤花子"]},
    "loan-text": {"source": "text", "doc_type": "借用書", "texts": ["借用書", "令和6年4月1日"],
                  "names": ["山田太郎", "佐藤花子"]},
}


def _name_blacked(page, plan, name: str) -> bool | None:
    """ページの文字で name を探し、その字がみな黒塗りに入っているか。見つからなければ None。"""
    from .core.geometry import intersects

    chars = [c for c in page.chars if c.bbox is not None]
    text = "".join(c.text for c in chars)
    i = text.find(name)
    if i < 0:
        return None
    return all(any(intersects(c.bbox, b.rect) for b in plan.blacks) for c in chars[i:i + len(name)])


def run(src: Path, dest: Path, ocr_engine=None, expect: dict | None = None) -> dict:
    """読み込み → 自動の白抜き → 書き出し。問題があれば problems に入れ、ok を False にする。"""
    from .core import document, export

    pdf = document.open_document(Path(src), ocr_engine=ocr_engine)
    a = document.analyze(pdf)
    export.export_pdf(Path(src), a.plans, Path(dest))
    pages, problems = [], []
    if not a.plans:
        problems.append("ページがありません")
    for plan in a.plans:
        page = pdf.pages[plan.index]
        keeps, blacks = len(plan.keeps), len(plan.blacks)
        pages.append({"index": plan.index, "source": page.source, "chars": len(page.chars),
                      "keeps": keeps, "blacks": blacks, "black_kinds": sorted({b.reason for b in plan.blacks}),
                      "notes": list(plan.notes)})
        n = plan.index + 1
        if page.source == "none":
            problems.append(f"{n}ページ目: OCRが使えず読めませんでした")
        elif not page.chars:
            problems.append(f"{n}ページ目: 文字を読めませんでした")
        if keeps == 0:
            problems.append(f"{n}ページ目: 自動で白く残す所がありません")
        if blacks == 0:
            problems.append(f"{n}ページ目: 白い所の中の黒塗り（氏名など）がありません")
    doc_type = a.doc_type.name if a.doc_type else None
    if expect and a.plans:
        page, plan = pdf.pages[0], a.plans[0]
        if page.source != expect["source"]:
            problems.append(f"1ページ目の読み方が {page.source} でした（{expect['source']} のはず）")
        if expect["doc_type"] not in (doc_type or ""):
            problems.append(f"書類の種類が {doc_type} でした（{expect['doc_type']} のはず）")
        for t in expect["texts"]:
            if t not in page.text:
                problems.append(f"「{t}」を読めていません")
        for name in expect["names"]:
            ok = _name_blacked(page, plan, name)
            if ok is None:
                problems.append(f"名前「{name}」を読めていません")
            elif not ok:
                problems.append(f"名前「{name}」が黒く塗られていません")
    return {"ok": not problems, "problems": problems, "doc_type": doc_type, "pages": pages}


def check_gui() -> None:
    """画面の部品が読み込めて、窓を作れるか（窓は出さない）。Qt のプラットフォームの部品が欠けていれば落ちる。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication

    from .ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    win = MainWindow(use_ocr=False)
    win.close()
    app.processEvents()


def main(argv: list[str], models_dir: Path | None = None, gui: bool = True) -> int:
    if len(argv) not in (3, 4):
        if len(argv) >= 3:  # 結果のファイルが分かれば、そこにも書く（窓のアプリでは標準エラーが見えない）
            _write(Path(argv[2]), {"ok": False, "problems": ["引数の数が違います"]})
        raise SystemExit("使い方: kuronuri --selftest 入力.pdf 出力.pdf 結果.json [loan-scan|loan-text]")
    src, dest, report_path = (Path(a) for a in argv[:3])
    try:
        expect = None
        if len(argv) == 4:
            if argv[3] not in SAMPLES:
                raise ValueError(f"見本の種類が違います: {argv[3]}")
            expect = SAMPLES[argv[3]]
        from .core.ocr_engine import ModelsNotReady, OcrEngine, check_models, default_models_dir

        mdir = Path(models_dir) if models_dir else default_models_dir()
        try:
            check_models(mdir)
        except ModelsNotReady as e:
            report = {"ok": False, "problems": [f"OCRのモデルがそろっていません: {e}"]}
        else:
            report = run(src, dest, OcrEngine(models_dir=mdir), expect)
        report["models_dir"] = str(mdir)
        if gui:
            try:
                check_gui()
                report["gui"] = "ok"
            except Exception as e:  # 画面の部品が欠けていても、ほかの結果と一緒に残す
                report["gui"] = f"{type(e).__name__}: {e}"
                report["problems"].append(f"画面の部品を読み込めません: {type(e).__name__}: {e}")
                report["ok"] = False
    except Exception as e:  # 何で落ちたかを結果に残す（窓のアプリでは標準エラーが見えない）
        report = {"ok": False, "problems": [f"{type(e).__name__}: {e}"], "traceback": traceback.format_exc()}
    report["frozen"] = bool(getattr(sys, "frozen", False))
    if not _write(report_path, report):
        return 2
    return 0 if report["ok"] else 1


def _write(path: Path, report: dict) -> bool:
    """結果を書く。書けなければ隣に .err.txt を試し、それもだめなら False。"""
    text = json.dumps(report, ensure_ascii=False, indent=1)
    for p in (path, path.with_name(path.name + ".err.txt")):
        try:
            p.write_text(text, encoding="utf-8")
            return True
        except OSError:
            continue
    return False
