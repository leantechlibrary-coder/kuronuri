"""テストの共通部品。名前・住所・電話番号はすべて架空のもの。"""

from __future__ import annotations

from pathlib import Path

import pytest

TINY_OCR = Path(__file__).resolve().parent / "fixtures" / "tiny_ocr"


def tiny_hashes() -> dict[str, str]:
    from kuronuri.core.ocr_engine import sha256_of

    return {f"{p.parent.name}/{p.name}": sha256_of(p) for p in TINY_OCR.rglob("inference.*")}


def make_tiny_ocr():
    """本物と同じ入出力の形の小さなモデルで動くOCR（読み取る中身はでたらめ）。"""
    from kuronuri.core.ocr_engine import OcrEngine

    return OcrEngine(models_dir=TINY_OCR, expected_hashes=tiny_hashes())


def make_pdf(path: Path, pages: list[list[tuple[float, float, str, float]]], scanned: bool = False) -> Path:
    """pages：ページごとの [(x, y, 文字, 大きさ)]。scanned=True なら文字の層のない画像のPDFにする。"""
    import pymupdf

    doc = pymupdf.open()
    for items in pages:
        page = doc.new_page(width=595, height=842)
        for x, y, text, size in items:
            page.insert_text((x, y), text, fontname="japan", fontsize=size)
    if scanned:
        out = pymupdf.open()
        for page in doc:
            pix = page.get_pixmap(dpi=150)
            p = out.new_page(width=page.rect.width, height=page.rect.height)
            p.insert_image(p.rect, stream=pix.tobytes("png"))
        out.save(str(path))
        out.close()
    else:
        doc.set_metadata({"author": "架空 作成者"})
        doc.save(str(path))
    doc.close()
    return Path(path)


# 架空の借用書
LOAN_LINES = [
    (230, 70, "借用書", 22),
    (60, 120, "貸主　山田太郎　殿", 12),
    (60, 160, "私は、貸主山田太郎から、令和6年4月1日、金100万円を借り受けました。", 11),
    (60, 185, "返済期日", 11),
    (60, 205, "令和7年3月31日", 11),
    (60, 230, "利息は年3パーセントとし、遅延損害金は年14.6パーセントとします。", 11),
    (60, 255, "分割金の支払を2回怠ったときは、期限の利益を失います。", 11),
    (60, 300, "令和6年4月1日", 11),
    (60, 330, "住所　東京都千代田区架空町一丁目2番3号", 11),
    (60, 355, "借主　佐藤花子　㊞", 11),
    (60, 380, "電話　03-1234-5678", 11),
]


@pytest.fixture
def loan_pdf(tmp_path):
    return make_pdf(tmp_path / "借用書.pdf", [LOAN_LINES])
