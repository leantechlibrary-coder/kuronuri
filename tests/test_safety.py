"""書き出しで見せすぎないこと・失敗しても黙らないことのテスト（PR #1 のレビューで足した）。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pymupdf
import pytest

from conftest import LOAN_LINES, make_pdf
from kuronuri.core import document, export
from kuronuri.core.layout import lines_of
from kuronuri.core.plan import MANUAL, Box


def _img(page):
    pix = page.get_pixmap(dpi=export.EXPORT_DPI)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]


def _dark(img, rect):
    s = export.EXPORT_DPI / 72
    x0, y0, x1, y1 = (int(v * s) for v in rect)
    return img[y0:y1, x0:x1].mean() < 5


def _line(page_text, needle):
    return next(ln for ln in lines_of(page_text) if needle in ln.text)


def test_check_output_refuses_text_and_metadata(tmp_path):
    p = make_pdf(tmp_path / "t.pdf", [[(72, 100, "山田太郎", 12)]])  # 文字の層とメタデータがある
    with pytest.raises(export.ExportError):
        export.check_output(p, 1)


def test_export_failure_is_reported_and_leaves_no_temp(loan_pdf, tmp_path, monkeypatch):
    a = document.analyze(document.open_document(loan_pdf))
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    def locked(*_args, **_kw):
        raise PermissionError("開かれている")

    monkeypatch.setattr(export.os, "replace", locked)
    with pytest.raises(export.ExportError):
        export.export_pdf(loan_pdf, a.plans, out_dir / "o.pdf")
    assert list(out_dir.iterdir()) == []


def test_black_box_wins_over_white(loan_pdf, tmp_path):
    a = document.analyze(document.open_document(loan_pdf))
    plan = a.plans[0]
    black = (100, 300, 300, 400)
    plan.blacks.insert(0, Box(black, MANUAL, "手"))
    plan.keeps.append(Box((0, 0, plan.width, plan.height), MANUAL, "手"))
    out = export.export_pdf(loan_pdf, a.plans, tmp_path / "o.pdf")
    doc = pymupdf.open(str(out))
    assert _dark(_img(doc[0]), black)
    doc.close()


def test_multi_page_masks_each_page(tmp_path):
    src = make_pdf(tmp_path / "two.pdf", [[(72, 100, "表紙", 20)], LOAN_LINES])
    pdf = document.open_document(src)
    a = document.analyze(pdf)
    out = export.export_pdf(src, a.plans, tmp_path / "o.pdf")
    doc = pymupdf.open(str(out))
    assert doc.page_count == 2
    assert _dark(_img(doc[1]), _line(pdf.pages[1], "住所").bbox)
    doc.close()


@pytest.mark.parametrize("rotation", [90, 270])
def test_rotated_page_masks_in_viewed_orientation(tmp_path, rotation):
    src = make_pdf(tmp_path / "r0.pdf", [LOAN_LINES])
    d = pymupdf.open(str(src))
    d[0].set_rotation(rotation)
    rot = tmp_path / "r.pdf"
    d.save(str(rot))
    d.close()
    pdf = document.open_document(rot)
    a = document.analyze(pdf)
    out = export.export_pdf(rot, a.plans, tmp_path / "o.pdf")
    doc = pymupdf.open(str(out))
    page = doc[0]
    assert (round(page.rect.width), round(page.rect.height)) == (842, 595)
    assert page.get_text().strip() == ""
    assert _dark(_img(page), _line(pdf.pages[0], "住所").bbox)
    doc.close()
