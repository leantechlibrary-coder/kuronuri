"""白抜き以外を黒くした画像のPDFを書き出す。元の文字の層・注釈・しおり・メタデータは残さない。

手順
1. ページを画像にする（EXPORT_DPI）
2. 真っ黒の画像を用意し、白抜きの四角の所だけ元の画像を写す
3. 黒塗りの四角を黒で塗る（白抜きより強い）
4. 画像だけのPDFにする。一時ファイルに書き、文字の層がないことを確かめてから名前を付ける
"""

from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path

from .pdf_text import PdfError, open_pdf, render
from .plan import PagePlan

EXPORT_DPI = 200


class ExportError(Exception):
    pass


def _px(r, scale, w, h):
    x0, y0, x1, y1 = (int(round(v * scale)) for v in r)
    return max(0, x0), max(0, y0), min(w, x1), min(h, y1)


def masked_image(page, plan: PagePlan, dpi: int = EXPORT_DPI):
    """白抜きだけ見える画像（numpy、H×W×3）。"""
    import numpy as np

    img = render(page, dpi)
    h, w = img.shape[:2]
    scale = dpi / 72.0
    out = np.zeros_like(img)
    for b in plan.keeps:
        x0, y0, x1, y1 = _px(b.rect, scale, w, h)
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = img[y0:y1, x0:x1]
    for b in plan.blacks:
        x0, y0, x1, y1 = _px(b.rect, scale, w, h)
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = 0
    return out


def _png(img) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def check_output(path: Path, page_count: int) -> None:
    """書き出したPDFに文字の層・注釈・しおり・メタデータが残っていないか確かめる。"""
    import pymupdf

    doc = pymupdf.open(str(path))
    try:
        if doc.page_count != page_count:
            raise ExportError("書き出したPDFのページ数が元と合いません。")
        for p in doc:
            if p.get_text("text").strip():
                raise ExportError("書き出したPDFに文字の層が残っています。")
            if list(p.annots()) or list(p.widgets()):
                raise ExportError("書き出したPDFに注釈やフォームが残っています。")
        if doc.get_toc():
            raise ExportError("書き出したPDFにしおりが残っています。")
        meta = {k: v for k, v in (doc.metadata or {}).items() if v and k not in ("format", "encryption")}
        if meta:
            raise ExportError("書き出したPDFに作成者などの情報が残っています。")
    finally:
        doc.close()


def export_pdf(src: Path, plans: list[PagePlan], dest: Path, dpi: int = EXPORT_DPI) -> Path:
    """dest に書き出す。元のファイル src は読むだけ。"""
    import pymupdf

    src, dest = Path(src), Path(dest)
    if src.resolve() == dest.resolve():
        raise ExportError("元のファイルと同じ名前には書き出せません。")
    doc = open_pdf(src)
    out = pymupdf.open()
    try:
        if len(plans) != doc.page_count:
            raise ExportError("ページの数が読み込んだときと違います。もう一度開き直してください。")
        for page, plan in zip(doc, plans):
            img = masked_image(page, plan, dpi)
            # 見たままの向きの大きさでページを作る（回転したページも同じ向きで出す）
            w, h = plan.width, plan.height
            p = out.new_page(width=w, height=h)
            p.insert_image(p.rect, stream=_png(img))
        out.set_metadata({})
        fd, tmp = tempfile.mkstemp(suffix=".pdf", dir=str(dest.parent), prefix=".kuronuri-")
        os.close(fd)
        tmp = Path(tmp)
        try:
            out.save(str(tmp), garbage=4, deflate=True, no_new_id=True)
            check_output(tmp, doc.page_count)
            os.replace(tmp, dest)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
    except PdfError as e:
        raise ExportError(str(e)) from e
    except (OSError, RuntimeError) as e:
        # 書き出し先が別のアプリで開かれている・書き込めない・PDFの処理に失敗した、など
        raise ExportError("書き出せませんでした。書き出し先のファイルが別のアプリで開かれていないか、"
                          "書き込める場所かを確かめてください。") from e
    finally:
        out.close()
        doc.close()
    return dest
