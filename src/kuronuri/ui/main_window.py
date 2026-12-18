"""kuronuri の画面。PDF（またはWord）を開き、白抜きと黒塗りを確かめて、画像のPDFで書き出す。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QKeySequence
from PyQt6.QtWidgets import (
    QComboBox, QFileDialog, QInputDialog, QLabel, QMainWindow, QMessageBox, QProgressDialog, QToolBar,
    QVBoxLayout, QWidget,
)

from ..core import doctypes, document, export, word
from ..core.document import Analysis
from ..core.ocr_engine import ModelsNotReady, OcrEngine, check_models, default_models_dir
from ..core.pdf_text import PdfError, open_pdf, render
from .page_view import DISPLAY_DPI, MODE_BLACK, MODE_KEEP, PageView

APP_TITLE = "kuronuri"
AUTO_DOC = "（自動で当てる）"
NO_CASE = "（事件類型を選ばない）"


def make_ocr_engine():
    """OCRのモデルがあれば使う。なければ None（スキャンのページは手で囲む）。"""
    try:
        check_models(default_models_dir())
    except ModelsNotReady:
        return None
    return OcrEngine()


class Loader(QObject):
    progress = pyqtSignal(int, int)
    done = pyqtSignal(object, str)  # (Analysis か None, エラーの文)

    def __init__(self, path: Path, doc_type_id, case_id, must_hide, ocr_engine):
        super().__init__()
        self.path, self.doc_type_id, self.case_id = path, doc_type_id, case_id
        self.must_hide, self.ocr_engine = must_hide, ocr_engine

    def run(self):
        try:
            pdf = document.open_document(self.path, self.ocr_engine, lambda i, n: self.progress.emit(i, n))
            self.done.emit(document.analyze(pdf, self.doc_type_id, self.case_id, self.must_hide), "")
        except (PdfError, word.WordError) as e:
            self.done.emit(None, str(e))
        except Exception:
            self.done.emit(None, "読み込みの途中で問題が起きました。")


class MainWindow(QMainWindow):
    def __init__(self, ocr_engine=None, use_ocr: bool = True):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1000, 900)
        self.catalog = doctypes.load()
        self.ocr_engine = ocr_engine if ocr_engine is not None else (make_ocr_engine() if use_ocr else None)
        self.analysis: Analysis | None = None
        self.src_pdf: Path | None = None  # 読み込んだPDF（WordならPDFにしたもの）
        self.src_name: Path | None = None  # 利用者が選んだファイル
        self.page = 0
        self.must_hide: list[str] = []
        self._doc = None  # 表示用に開いたPDF
        self._thread = None

        self.view = PageView()
        self.view.changed.connect(self._update_status)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.notes.setStyleSheet("color: #b36b00;")
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.notes)
        lay.addWidget(self.view, 1)
        self.setCentralWidget(central)
        self._build_toolbar()
        self._update_status()

    # --- 部品 ---

    def _build_toolbar(self):
        tb = QToolBar("操作")
        tb.setMovable(False)
        self.addToolBar(tb)
        self.act_open = QAction("開く…", self, shortcut=QKeySequence.StandardKey.Open, triggered=self.choose_file)
        tb.addAction(self.act_open)
        tb.addSeparator()
        self.case_box = QComboBox()
        self.case_box.addItem(NO_CASE, None)
        for c in self.catalog.case_types:
            self.case_box.addItem(c.name, c.id)
        self.case_box.setToolTip("事件類型を選ぶと、その類型によく出る書類から先に当てます")
        tb.addWidget(self.case_box)
        self.doc_box = QComboBox()
        self.doc_box.addItem(AUTO_DOC, None)
        for d in self.catalog.doc_types:
            self.doc_box.addItem(d.name, d.id)
        self.doc_box.setToolTip("書類の種類。変えると自動の白抜きを選び直します")
        self.doc_box.activated.connect(lambda _i: self.reselect())
        tb.addWidget(self.doc_box)
        tb.addAction(QAction("自動で選び直す", self, triggered=self.reselect))
        tb.addSeparator()
        group = QActionGroup(self)
        self.act_keep = QAction("白抜きを描く", self, checkable=True, checked=True,
                                triggered=lambda: self._set_mode(MODE_KEEP))
        self.act_black = QAction("黒塗りを描く", self, checkable=True, triggered=lambda: self._set_mode(MODE_BLACK))
        for a in (self.act_keep, self.act_black):
            group.addAction(a)
            tb.addAction(a)
        tb.addSeparator()
        tb.addAction(QAction("◀ 前", self, shortcut="PgUp", triggered=lambda: self.go(self.page - 1)))
        tb.addAction(QAction("次 ▶", self, shortcut="PgDown", triggered=lambda: self.go(self.page + 1)))
        tb.addSeparator()
        tb.addAction(QAction("必ず隠す語…", self, triggered=self.edit_must_hide))
        self.act_export = QAction("書き出す…", self, shortcut="Ctrl+S", triggered=self.choose_export)
        tb.addAction(self.act_export)

    def _set_mode(self, mode):
        self.view.mode = mode

    # --- 読み込み ---

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "白抜きにするファイル", "",
                                              "PDF・Word (*.pdf *.docx *.doc *.rtf *.odt)")
        if path:
            self.load(Path(path))

    def load(self, path: Path):
        path = Path(path)
        try:
            pdf_path = word.to_pdf(path) if word.is_word(path) else path
        except word.WordError as e:
            QMessageBox.warning(self, APP_TITLE, str(e))
            return
        self.src_name, self.src_pdf = path, pdf_path
        self._run_loader(Loader(pdf_path, self.doc_box.currentData(), self.case_box.currentData(),
                                self.must_hide, self.ocr_engine))

    def _run_loader(self, loader: Loader):
        dlg = QProgressDialog("読み込んでいます…", None, 0, 0, self)
        dlg.setWindowTitle(APP_TITLE)
        dlg.setMinimumDuration(300)
        loader.progress.connect(lambda i, n: (dlg.setMaximum(n), dlg.setValue(i),
                                              dlg.setLabelText(f"{n}ページ中{i + 1}ページ目を読んでいます")))
        loader.done.connect(lambda a, err: (dlg.close(), self._loaded(a, err)))
        thread = QThread(self)
        loader.moveToThread(thread)
        thread.started.connect(loader.run)
        loader.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        self._thread, self._loader = thread, loader
        thread.start()

    def _loaded(self, analysis: Analysis | None, err: str):
        if analysis is None:
            QMessageBox.warning(self, APP_TITLE, err or "読み込めませんでした。")
            return
        if self._doc is not None:
            self._doc.close()
        self.analysis = analysis
        self._doc = open_pdf(self.src_pdf)
        self.setWindowTitle(f"{APP_TITLE} - {self.src_name.name}")
        self.go(0)

    # --- 表示 ---

    def go(self, i: int):
        if not self.analysis:
            return
        i = max(0, min(i, len(self.analysis.plans) - 1))
        self.page = i
        img = render(self._doc[i], DISPLAY_DPI)
        self.view.show_page(img, self.analysis.plans[i])
        self._update_status()

    def _update_status(self):
        a = self.analysis
        if not a:
            self.statusBar().showMessage("「開く…」でPDFかWordのファイルを選んでください。")
            self.notes.setText("")
            return
        plan = a.plans[self.page]
        kind = a.doc_type.name if a.doc_type else "分かりませんでした（手で選べます）"
        review = [p.index + 1 for p in a.plans if p.notes]
        msg = (f"{len(a.plans)}ページ中{self.page + 1}ページ目　書類の種類：{kind}　"
               f"このページの白抜き{len(plan.keeps)}か所・黒塗り{len(plan.blacks)}か所")
        if review:
            msg += f"　見たほうがよいページ：{', '.join(map(str, review))}"
        self.statusBar().showMessage(msg)
        self.notes.setText("\n".join(plan.notes))

    # --- 選び直し・必ず隠す語 ---

    def reselect(self):
        a = self.analysis
        if not a:
            return
        doc_id = self.doc_box.currentData()
        doc_type = self.catalog.doc(doc_id) if doc_id else doctypes.classify(
            document.head_text(a.pdf), self.catalog, self.case_box.currentData())
        a.doc_type = doc_type
        a.plans = document.auto_plan(a.pdf, doc_type, self.must_hide, plans=a.plans)
        self.go(self.page)

    def edit_must_hide(self):
        text, ok = QInputDialog.getMultiLineText(
            self, APP_TITLE, "必ず黒く塗る語（1行に1つ。保存しません）", "\n".join(self.must_hide))
        if ok:
            self.must_hide = [w.strip() for w in text.splitlines() if w.strip()]
            self.reselect()

    # --- 書き出し ---

    def default_export_path(self) -> Path:
        return self.src_name.with_name(self.src_name.stem + "_kuronuri.pdf")

    def choose_export(self):
        if not self.analysis:
            return
        path, _ = QFileDialog.getSaveFileName(self, "書き出す先", str(self.default_export_path()), "PDF (*.pdf)")
        if path:
            self.export_to(Path(path))

    def export_to(self, dest: Path, quiet: bool = False) -> bool:
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_suffix(".pdf")
        if self.src_name and dest.resolve() == self.src_name.resolve():
            QMessageBox.warning(self, APP_TITLE, "元のファイルと同じ名前には書き出せません。")
            return False
        try:
            export.export_pdf(self.src_pdf, self.analysis.plans, dest)
        except export.ExportError as e:
            QMessageBox.warning(self, APP_TITLE, str(e))
            return False
        if not quiet:
            QMessageBox.information(self, APP_TITLE, f"書き出しました：{dest.name}\n白抜きの所だけが見える画像のPDFです。")
        return True
