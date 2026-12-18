"""自動の白抜き・黒塗り・書き出しのテスト（架空の書類で）。"""

from __future__ import annotations

import numpy as np
import pymupdf
import pytest

from conftest import LOAN_LINES, make_pdf
from kuronuri.core import doctypes, document, export
from kuronuri.core.geometry import intersects
from kuronuri.core.layout import lines_of
from kuronuri.core.plan import MANUAL, Box


def _line(pdf, needle):
    return next(ln for ln in lines_of(pdf.pages[0]) if needle in ln.text)


def _kept(plan, line):
    return any(intersects(b.rect, line.bbox) for b in plan.keeps)


def _blacked(plan, line):
    return any(intersects(b.rect, line.bbox) for b in plan.blacks)


def test_catalog_loads_and_every_case_has_documents_and_sources():
    cat = doctypes.load()
    assert len(cat.case_types) >= 7
    for c in cat.case_types:
        assert c.documents
        for s in c.sources:
            assert s in cat.sources
    for d in cat.doc_types:
        for s in d.sources:
            assert s in cat.sources, (d.id, s)
        assert d.items and d.title_keywords


def test_classify_picks_doc_type_from_title():
    assert doctypes.classify("借用書").id == "kinsen_shohi"
    assert doctypes.classify("建物賃貸借契約書").id == "chintai_keiyaku"
    assert doctypes.classify("工事請負契約書").id == "ukeoi_keiyaku"
    assert doctypes.classify("全部事項証明書（建物）").id == "toki_jiko"
    assert doctypes.classify("こんにちは") is None


def test_auto_keeps_title_dates_amounts_items_and_body(loan_pdf):
    pdf = document.open_document(loan_pdf)
    a = document.analyze(pdf)
    assert a.doc_type.id == "kinsen_shohi"
    plan = a.plans[0]
    for needle in ("借用書", "金100万円", "返済期日", "令和7年3月31日", "利息は", "期限の利益"):
        assert _kept(plan, _line(pdf, needle)), needle


def test_auto_does_not_keep_personal_fields(loan_pdf):
    pdf = document.open_document(loan_pdf)
    plan = document.analyze(pdf).plans[0]
    for needle in ("住所", "借主　佐藤花子", "電話", "貸主　山田太郎　殿"):
        assert not _kept(plan, _line(pdf, needle)), needle


def test_names_inside_kept_lines_are_blacked(loan_pdf):
    pdf = document.open_document(loan_pdf)
    plan = document.analyze(pdf).plans[0]
    body = _line(pdf, "金100万円")
    assert _kept(plan, body)
    # 「貸主山田太郎」の山田太郎の所が黒くなる
    s = body.text.index("山田太郎")
    name_box = body.char_boxes[s]
    assert any(intersects(b.rect, name_box) for b in plan.blacks)


def test_must_hide_words_are_blacked(tmp_path):
    p = make_pdf(tmp_path / "a.pdf", [[(60, 100, "本件の取引先は架空商事との間で、毎月の支払をしていました。", 11)]])
    pdf = document.open_document(p)
    plan = document.analyze(pdf, must_hide=["架空商事"]).plans[0]
    ln = _line(pdf, "架空商事")
    box = ln.char_boxes[ln.text.index("架空商事")]
    assert any(intersects(b.rect, box) for b in plan.blacks)


def test_manual_boxes_survive_reselection(loan_pdf):
    pdf = document.open_document(loan_pdf)
    a = document.analyze(pdf)
    a.plans[0].keeps.append(Box((10, 10, 50, 50), MANUAL))
    a.plans[0].blacks.append(Box((60, 60, 80, 80), MANUAL))
    plans = document.auto_plan(pdf, doctypes.load().doc("chintai_keiyaku"), plans=a.plans)
    assert any(b.source == MANUAL and b.rect == (10, 10, 50, 50) for b in plans[0].keeps)
    assert any(b.source == MANUAL and b.rect == (60, 60, 80, 80) for b in plans[0].blacks)


def _region_dark(img, rect, dpi=export.EXPORT_DPI):
    s = dpi / 72
    x0, y0, x1, y1 = (int(v * s) for v in rect)
    return img[y0:y1, x0:x1].mean() < 5


def test_export_is_image_only_and_masks(loan_pdf, tmp_path):
    pdf = document.open_document(loan_pdf)
    a = document.analyze(pdf)
    out = export.export_pdf(loan_pdf, a.plans, tmp_path / "out.pdf")
    doc = pymupdf.open(str(out))
    page = doc[0]
    assert page.get_text().strip() == ""
    assert not {k: v for k, v in doc.metadata.items() if v and k not in ("format", "encryption")}
    pix = page.get_pixmap(dpi=export.EXPORT_DPI)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
    # 住所の行（白抜きにしていない）は真っ黒
    assert _region_dark(img, _line(pdf, "住所").bbox)
    # 本文の行は見えている（白い所がある）
    body = _line(pdf, "期限の利益")
    s = export.EXPORT_DPI / 72
    x0, y0, x1, y1 = (int(v * s) for v in body.bbox)
    assert img[y0:y1, x0:x1].max() > 200
    # 本文の中の名前は黒い
    name = _line(pdf, "金100万円")
    i = name.text.index("山田太郎")
    nb = name.char_boxes[i]
    assert _region_dark(img, (nb[0] + 1, nb[1] + 1, name.char_boxes[i + 3][2] - 1, nb[3] - 1))
    doc.close()


def test_export_refuses_same_path(loan_pdf):
    pdf = document.open_document(loan_pdf)
    a = document.analyze(pdf)
    with pytest.raises(export.ExportError):
        export.export_pdf(loan_pdf, a.plans, loan_pdf)


def test_scanned_page_without_ocr_is_manual_only(tmp_path):
    p = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    pdf = document.open_document(p, ocr_engine=None)
    a = document.analyze(pdf)
    assert a.plans[0].keeps == []
    assert any("手で囲んで" in n for n in a.plans[0].notes)
    out = export.export_pdf(p, a.plans, tmp_path / "o.pdf")
    doc = pymupdf.open(str(out))
    pix = doc[0].get_pixmap(dpi=50)
    assert max(pix.samples) == 0  # 何も囲まなければ全部黒
    doc.close()


class FakeOcr:
    """決まった行を返すOCR（本物のモデルがない所で、スキャンの流れを確かめる）。"""

    def __init__(self, lines):
        self.lines = lines

    def recognize(self, img, page_no=None):
        from kuronuri.core.ocr_engine import OcrLine

        s = 300 / 72  # pdf_text.OCR_DPI
        out = []
        for x, y, text, size in self.lines:
            w = size * len(text)
            poly = [(x * s, (y - size) * s), ((x + w) * s, (y - size) * s), ((x + w) * s, y * s), (x * s, y * s)]
            boxes = [((x + k * size) * s, (y - size) * s, (x + (k + 1) * size) * s, y * s) for k in range(len(text))]
            out.append(OcrLine(text, poly, 0.99, boxes))
        return out


def test_scanned_page_with_ocr_gets_auto_selection(tmp_path):
    p = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    pdf = document.open_document(p, ocr_engine=FakeOcr(LOAN_LINES))
    a = document.analyze(pdf)
    assert a.doc_type.id == "kinsen_shohi"
    plan = a.plans[0]
    assert _kept(plan, _line(pdf, "期限の利益"))
    assert not _kept(plan, _line(pdf, "住所"))
    body = _line(pdf, "金100万円")
    nb = body.char_boxes[body.text.index("山田太郎")]
    assert any(intersects(b.rect, nb) for b in plan.blacks)


def test_tiny_ocr_engine_runs_through(tmp_path):
    from conftest import make_tiny_ocr

    p = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    pdf = document.open_document(p, ocr_engine=make_tiny_ocr())
    a = document.analyze(pdf)
    assert len(a.plans) == 1
