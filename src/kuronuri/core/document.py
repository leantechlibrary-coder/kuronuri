"""PDFを読み、ページごとに自動の白抜き・黒塗りを決める。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import autoselect, doctypes, redact
from .doctypes import DocType
from .layout import lines_of
from .pdf_text import PdfDoc, read_pdf
from .plan import AUTO, Box, PagePlan


@dataclass
class Analysis:
    pdf: PdfDoc
    plans: list[PagePlan]
    doc_type: DocType | None
    case_id: str | None = None
    must_hide: list[str] = field(default_factory=list)


def head_text(pdf: PdfDoc) -> str:
    """1ページ目の上のほう（35%）の文字。書類の種類を当てるのに使う。"""
    if not pdf.pages:
        return ""
    p = pdf.pages[0]
    lines = lines_of(p)
    head = [ln.text for ln in lines if ln.bbox[1] <= p.height * 0.35]
    # 字間のあいた表題は1字ずつの行に分かれているので、つないだ形も足す（「領\n収\n書」では当たらない）
    return "\n".join(head + autoselect.spaced_titles(lines, p))


def first_page_text(pdf: PdfDoc) -> str:
    """1ページ目の文字全部。書類の種類が表題だけで決まらないとき、項目の当たり具合で決めるのに使う。"""
    return pdf.pages[0].text if pdf.pages else ""


def open_document(path: Path, ocr_engine=None, progress: Callable[[int, int], None] | None = None) -> PdfDoc:
    return read_pdf(Path(path), ocr_engine=ocr_engine, progress=progress)


def auto_plan(pdf: PdfDoc, doc_type: DocType | None, must_hide: list[str] | None = None,
              plans: list[PagePlan] | None = None) -> list[PagePlan]:
    """自動の白抜き・黒塗りを決め直す。plans を渡すと、手で付けたものは残して自動の分だけ入れ替える。"""
    catalog = doctypes.load()
    all_titles = tuple(k for d in catalog.doc_types for k in d.title_keywords)
    detector = redact.make_detector(must_hide)
    blacks_by_page = redact.find_blacks_doc(pdf.pages, detector)
    out: list[PagePlan] = []
    for i, page in enumerate(pdf.pages):
        plan = plans[i] if plans else PagePlan(page.index, page.width, page.height)
        lines = lines_of(page)
        picks = autoselect.pick_lines(lines, page, doc_type, all_titles)
        keeps = [Box(autoselect.keep_rect(p.line, page), AUTO, p.reason) for p in picks]
        picked = {id(p.line) for p in picks}
        # 欄の行（住所・本人確認欄など）は残さないが、その中の日付（生年月日でないもの）だけは残す
        keeps += [Box(r, AUTO, "日付") for ln in lines
                  if id(ln) not in picked and autoselect.is_personal_field(ln)
                  for r in autoselect.field_date_rects(ln, page)]
        blacks = [Box(r, AUTO, kind) for r, kind in blacks_by_page[i]]
        plan.replace_auto(keeps, blacks)
        plan.notes = list(page.reasons)
        out.append(plan)
    return out


def analyze(pdf: PdfDoc, doc_type_id: str | None = None, case_id: str | None = None,
            must_hide: list[str] | None = None) -> Analysis:
    catalog = doctypes.load()
    doc_type = catalog.doc(doc_type_id) if doc_type_id else doctypes.classify(head_text(pdf), catalog, case_id,
                                                                                   first_page_text(pdf))
    plans = auto_plan(pdf, doc_type, must_hide)
    return Analysis(pdf, plans, doc_type, case_id, list(must_hide or []))
