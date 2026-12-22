"""PDFを読み、ページごとに自動の白抜き・黒塗りを決める。"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

from . import autoselect, doctypes, redact
from .doctypes import DocType
from .layout import lines_of
from .pdf_text import OCR_DPI, PageText, PdfDoc, PdfError, open_pdf, pending_page, read_page, read_pdf
from .pdf_text import is_complete  # noqa: F401  書き出す前に全部読み終えたか確かめる（画面から使う）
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


class Cancelled(Exception):
    """読み込みを途中でやめた（画面を閉じたときなど）。"""


class OcrCache:
    """読んだ結果を、アプリを開いている間だけメモリに覚えておく（同じファイルをもう一度開いたらOCRし直さない）。

    ディスクには何も書かない。覚えるのは最後まで読み終えたものだけ（1ページ目だけ読んだものは覚えない）。
    同じファイルかどうかは中身（SHA-256）で見る。名前が同じでも中身が違えば読み直す。
    OCRなしで読んだもの（読めないページ）は、OCRありのときには使わない。古いものから忘れる。
    """

    def __init__(self, max_files: int = 10):
        self.max_files = max_files
        self._items: OrderedDict[tuple, tuple[PageText, ...]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._items)

    @staticmethod
    def key(data: bytes, ocr: bool, ocr_dpi: int) -> tuple:
        return (hashlib.sha256(data).hexdigest(), ocr, ocr_dpi)

    def get(self, key: tuple) -> list[PageText] | None:
        pages = self._items.get(key)
        if pages is None:
            return None
        self._items.move_to_end(key)
        return list(pages)

    def put(self, key: tuple, pages: list[PageText]) -> None:
        self._items[key] = tuple(pages)
        self._items.move_to_end(key)
        while len(self._items) > self.max_files:
            self._items.popitem(last=False)


def read_stages(path: Path, ocr_engine=None, progress: Callable[[int, int], None] | None = None,
                cache: OcrCache | None = None, cancelled: Callable[[], bool] = lambda: False,
                ocr_dpi: int = OCR_DPI) -> Iterator[PdfDoc]:
    """PDFを読み、まず1ページ目だけ読んだもの（残りは「まだ読んでいない」ページ）を、次に全部読んだものを返す。

    1ページだけのファイルや、覚えている（cache にある）ファイルは、全部読んだもの1つだけを返す。
    まだ読んでいないページは文字がないので、自動の白抜きは1つもできない（全部黒）。is_complete で見分ける。
    cancelled() が真になったら、次のページを読む前に Cancelled を投げる。
    """
    path = Path(path)
    key = data = None
    if cache is not None:
        # 中身は1回だけ読み、その中身で覚え、その中身から開く（読む間にファイルが変わっても食い違わない）
        try:
            data = path.read_bytes()
        except OSError as e:
            raise PdfError("ファイルを読めませんでした。ほかのアプリで開いていないか、場所が変わっていないか"
                           "確かめてください。") from e
        key = OcrCache.key(data, ocr_engine is not None, ocr_dpi)
        hit = cache.get(key)
        if hit is not None:
            if progress:
                progress(len(hit), len(hit))
            yield PdfDoc(path, hit)
            return
    doc = open_pdf(path, data)
    try:
        n = doc.page_count
        pages: list[PageText] = []
        for i in range(n):
            if cancelled():
                raise Cancelled()
            if progress:
                progress(i, n)
            pages.append(read_page(doc[i], i, ocr_engine, ocr_dpi))
            if i == 0 and n > 1:
                yield PdfDoc(path, pages + [pending_page(doc[j], j) for j in range(1, n)])
        if progress:
            progress(n, n)
    finally:
        doc.close()
    if key is not None:
        cache.put(key, pages)
    yield PdfDoc(path, list(pages))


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
