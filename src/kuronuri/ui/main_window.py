"""kuronuri の画面。PDF（またはWord）を開き、白抜きと黒塗りを確かめて、画像のPDFで書き出す。"""

from __future__ import annotations

import shutil
import tempfile
import threading
import traceback
from datetime import date
from pathlib import Path

from PyQt6.QtCore import QObject, QSettings, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QKeySequence
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QProgressDialog, QPushButton, QToolBar, QVBoxLayout, QWidget,
)

from ..core import doctypes, document, export, history, warmup, word
from ..core.detect import DictionaryError
from ..core.document import Analysis
from ..core.ocr_engine import ModelsNotReady, OcrEngine, OcrResultError, check_models, default_models_dir
from ..core.pdf_text import PdfError, open_pdf, render
from .page_view import DISPLAY_DPI, MODE_BLACK, MODE_KEEP, PageView

APP_TITLE = "kuronuri"
AUTO_DOC = "（自動で当てる）"
ALL_CASES = "すべて"
ORDER_KEY = "category_order"  # 事件類型（大分類）の並び。設定に覚える


def app_settings() -> QSettings:
    """このPCの設定（事件類型の並びなど）。外には送らない。"""
    return QSettings("LeanTechLibrary", "kuronuri")


def ordered_categories(catalog, order) -> list:
    """設定の並び（id の一覧）に合わせた大分類。設定にない大分類は、一覧の順で後ろに足す。"""
    if isinstance(order, str):  # QSettings は1つだけの一覧を文字列で返すことがある
        order = [order]
    if not isinstance(order, (list, tuple)):
        order = []
    known = {g.id: g for g in catalog.categories}
    out = []
    for x in order:
        if isinstance(x, str) and x in known and known[x] not in out:
            out.append(known[x])
    out += [g for g in catalog.categories if g not in out]
    return out


CANCELLED = "読み込みをやめました。"


def make_ocr_engine():
    """OCRのモデルがあれば使う。なければ None（スキャンのページは手で囲む）。"""
    try:
        check_models(default_models_dir())
    except ModelsNotReady:
        return None
    return OcrEngine()


def default_export_path(src: Path, today: date | None = None) -> Path:
    """元のファイル名を使わない書き出し名（kuronuri_年月日_番号.pdf）。元の名前に当事者名があってもAIに渡らないように。"""
    stamp = (today or date.today()).strftime("%Y%m%d")
    n = 1
    while (p := src.parent / f"kuronuri_{stamp}_{n}.pdf").exists():
        n += 1
    return p


class Loaded:
    """読み込みの結果。成功したときだけ画面に入れる。"""

    def __init__(self, src_name: Path, src_pdf: Path, analysis: Analysis):
        self.src_name, self.src_pdf, self.analysis = src_name, src_pdf, analysis


class Loader(QObject):
    progress = pyqtSignal(int, int)
    first = pyqtSignal(int, object)  # (読み込みの番号, 1ページ目だけ読んだ Loaded)。残りはまだ読んでいる
    done = pyqtSignal(int, object, str)  # (読み込みの番号, 全部読んだ Loaded か None, エラーの文)

    def __init__(self, token: int, path: Path, work_dir: Path, doc_type_id, case_id, must_hide, ocr_engine,
                 cache: document.OcrCache | None = None):
        super().__init__()
        self.token, self.path, self.work_dir = token, path, work_dir
        self.doc_type_id, self.case_id = doc_type_id, case_id
        self.must_hide, self.ocr_engine = must_hide, ocr_engine
        self.cache = cache
        self._cancel = threading.Event()

    def cancel(self) -> None:
        """次のページを読む前にやめる（画面を閉じるとき）。"""
        self._cancel.set()

    def run(self):
        try:
            # Wordの変換もこのスレッドで行う（画面を止めない）
            pdf_path = word.to_pdf(self.path, self.work_dir) if word.is_word(self.path) else self.path
            for pdf in document.read_stages(pdf_path, self.ocr_engine, lambda i, n: self.progress.emit(i, n),
                                            cache=self.cache, cancelled=self._cancel.is_set):
                # 1ページ目だけのときも全部のときも、同じ事件類型・書類の種類で選ぶ。全部読んだら選び直す
                # （名前は書類全体で探すので、2ページ目以降で見つかった名前が1ページ目でも黒くなる）
                analysis = document.analyze(pdf, self.doc_type_id, self.case_id, self.must_hide)
                if document.is_complete(pdf):
                    self.done.emit(self.token, Loaded(self.path, pdf_path, analysis), "")
                else:
                    self.first.emit(self.token, Loaded(self.path, pdf_path, analysis))
        except document.Cancelled:
            self.done.emit(self.token, None, CANCELLED)
        except (PdfError, word.WordError, DictionaryError, ModelsNotReady, OcrResultError) as e:
            self.done.emit(self.token, None, str(e))
        except Exception as e:
            traceback.print_exc()
            self.done.emit(self.token, None, f"読み込みの途中で問題が起きました（{type(e).__name__}）。")


class OrderDialog(QDialog):
    """事件類型（大分類）の並びを変える。"""

    def __init__(self, categories, parent=None):
        super().__init__(parent)
        self.setWindowTitle("事件類型の並び")
        self.list = QListWidget()
        for g in categories:
            it = QListWidgetItem(g.name)
            it.setData(Qt.ItemDataRole.UserRole, g.id)
            self.list.addItem(it)
        self.list.setCurrentRow(0)
        up, down = QPushButton("上へ"), QPushButton("下へ")
        up.clicked.connect(lambda: self.shift(-1))
        down.clicked.connect(lambda: self.shift(1))
        side = QVBoxLayout()
        side.addWidget(up)
        side.addWidget(down)
        side.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.list, 1)
        row.addLayout(side)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("選ぶ欄に出す順（「すべて」はいつもいちばん上）"))
        lay.addLayout(row)
        lay.addWidget(buttons)

    def shift(self, d: int) -> None:
        i = self.list.currentRow()
        j = i + d
        if i < 0 or not 0 <= j < self.list.count():
            return
        it = self.list.takeItem(i)
        self.list.insertItem(j, it)
        self.list.setCurrentRow(j)

    def order(self) -> list[str]:
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]


class MainWindow(QMainWindow):
    def __init__(self, ocr_engine=None, use_ocr: bool = True, settings: QSettings | None = None):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.settings = settings if settings is not None else app_settings()
        self.catalog = doctypes.load()
        self.ocr_engine = ocr_engine if ocr_engine is not None else (make_ocr_engine() if use_ocr else None)
        self.analysis: Analysis | None = None
        self.src_pdf: Path | None = None  # 読み込んだPDF（WordならPDFにしたもの）
        self.src_name: Path | None = None  # 利用者が選んだファイル
        self.page = 0
        self.must_hide: list[str] = []
        self._doc = None  # 表示用に開いたPDF
        self._thread = None
        self._loader = None
        self._load_token = 0
        self._work_dir: Path | None = None  # Wordから変換したPDFを置く一時フォルダ
        self._partial_token: int | None = None  # 1ページ目だけ見せている読み込みの番号
        self._reading: tuple[int, int] | None = None  # 1ページ目を見せたあと、残りを読んでいる（読んだ数, 全部）
        self.ocr_cache = document.OcrCache()  # 開いている間だけ、読んだ結果を覚える（ディスクには残さない）
        warmup.warm_up(self.ocr_engine)  # モデルと辞書を裏で先に読んでおく（最初のファイルの待ちを減らす）

        self.history = history.History()  # 開いているファイルの「元に戻す・やり直し」
        self.view = PageView()
        self.view.changed.connect(self._update_status)
        self.view.before_change.connect(self._record)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.notes.setStyleSheet("color: #8a4500; font-weight: bold;")
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.notes)
        lay.addWidget(self.view, 1)
        self.setCentralWidget(central)
        self._flash = ""  # 元に戻した・やり直したことを、次に変えるまで知らせる
        self._sel = (None, None)  # 今の四角が、どの事件類型・書類の種類で選んだものか（元に戻すときに欄も戻す）
        self._build_toolbar()
        self._update_status()
        self._update_undo()
        self.fit_to_toolbars()

    # --- 部品 ---

    def _build_toolbar(self):
        # 2段に分ける（1段だとボタンが入りきらず、右端が「»」に隠れるため）
        tb = QToolBar("ファイルと種類")
        tb.setMovable(False)
        self.addToolBar(tb)
        self.act_open = QAction("開く…", self, shortcut=QKeySequence.StandardKey.Open, triggered=self.choose_file)
        tb.addAction(self.act_open)
        tb.addSeparator()
        tb.addWidget(QLabel(" 事件類型 "))
        self.case_box = QComboBox()
        self.case_box.setToolTip("事件類型を選ぶと、書類の種類の一覧をしぼり、その類型によく出る書類から先に当てます")
        self.case_box.activated.connect(lambda _i: self._case_changed())
        tb.addWidget(self.case_box)
        tb.addWidget(QLabel(" 書類の種類 "))
        self.doc_box = QComboBox()
        self.doc_box.setToolTip("書類の種類。変えると自動の白抜きを選び直します")
        # 長い名前に合わせて欄が広がると、1段目のボタンがはみ出す。欄は短めにし、開いた一覧では全部見せる
        self.doc_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.doc_box.setMinimumContentsLength(16)
        self.doc_box.activated.connect(lambda _i: self.reselect())
        tb.addWidget(self.doc_box)
        self._fill_case_box()
        self._fill_doc_box()
        self.act_reselect = QAction("自動で選び直す", self, triggered=lambda: self.reselect())
        tb.addAction(self.act_reselect)
        self.act_order = QAction("並びの設定…", self, triggered=self.edit_order)
        self.act_order.setToolTip("事件類型の並びを変えます（次に開いたときも同じ並び）")
        tb.addAction(self.act_order)
        self.addToolBarBreak()
        tb = QToolBar("描く・見る・書き出す")
        tb.setMovable(False)
        self.addToolBar(tb)
        self.act_undo = QAction("元に戻す", self, shortcut=QKeySequence.StandardKey.Undo, triggered=self.undo)
        self.act_redo = QAction("やり直し", self, shortcut="Ctrl+Y", triggered=self.redo)
        self.act_undo.setToolTip("描いた・消した・幅を変えた・選び直した四角を元に戻します（Ctrl+Z）")
        self.act_redo.setToolTip("元に戻したことをやり直します（Ctrl+Y）")
        tb.addAction(self.act_undo)
        tb.addAction(self.act_redo)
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
        tb.addAction(QAction("拡大", self, shortcut=QKeySequence.StandardKey.ZoomIn, triggered=self.view.zoom_in))
        tb.addAction(QAction("縮小", self, shortcut=QKeySequence.StandardKey.ZoomOut, triggered=self.view.zoom_out))
        tb.addAction(QAction("全体", self, shortcut="Ctrl+0", triggered=self.view.fit))
        tb.addSeparator()
        self.act_must_hide = QAction("必ず隠す語…", self, triggered=self.edit_must_hide)
        tb.addAction(self.act_must_hide)
        self.act_export = QAction("書き出す…", self, shortcut="Ctrl+S", triggered=self.choose_export)
        tb.addAction(self.act_export)

    def _set_mode(self, mode):
        self.view.mode = mode

    # --- 元に戻す・やり直し ---

    def _state(self):
        return history.snapshot(self.analysis, self._sel[0], self._sel[1], self.must_hide)

    def _record(self) -> None:
        """四角を変える直前の状態を覚える。"""
        if self.analysis:
            self.history.push(self._state())
            self._flash = ""
            self._update_undo()

    def _apply(self, current, state, word: str) -> None:
        """state に戻す。四角が変わったページが今のページでなければ、そのページを見せる
        （見えないページで名前の黒塗りが消えたりしないように）。同じページなら拡大はそのまま。"""
        history.restore(self.analysis, state)
        hide_changed = tuple(self.must_hide) != state.must_hide
        self.must_hide = list(state.must_hide)
        self.case_box.setCurrentIndex(max(self.case_box.findData(state.case_id), 0))
        self._fill_doc_box()
        self.doc_box.setCurrentIndex(max(self.doc_box.findData(state.doc_id), 0))
        self._sel = (state.case_id, state.doc_id)
        pages = history.changed_pages(current, state)
        notes = [f"{word}しました" + (f"（{'・'.join(str(i + 1) for i in pages[:5])}ページ目）" if pages else "")]
        if hide_changed:
            notes.append("必ず隠す語も" + word + "しました")
        self._flash = "。".join(notes) + "。"
        if pages and self.page not in pages:
            self.go(pages[0])
        else:
            self.view.refresh(self.analysis.plans[self.page])
            self._update_status()

    def undo(self) -> None:
        if self.analysis and self._thread is None and self.history.can_undo:
            cur = self._state()
            self._apply(cur, self.history.undo(cur), "元に戻")
        self._update_undo()

    def redo(self) -> None:
        if self.analysis and self._thread is None and self.history.can_redo:
            cur = self._state()
            self._apply(cur, self.history.redo(cur), "やり直")
        self._update_undo()

    def _update_undo(self) -> None:
        busy = self._thread is not None
        self.act_undo.setEnabled(not busy and self.history.can_undo)
        self.act_redo.setEnabled(not busy and self.history.can_redo)

    def fit_to_toolbars(self) -> None:
        """起動したとき、ボタンが全部見える幅にする（画面に入る大きさまで）。"""
        need = max(tb.sizeHint().width() for tb in self.findChildren(QToolBar)) + 24
        w, h = max(1000, need), 900
        screen = self.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            w, h = min(w, avail.width()), min(h, avail.height())
        self.resize(w, h)

    # --- 事件類型（大分類）と書類の種類 ---

    def _fill_case_box(self) -> None:
        current = self.case_box.currentData()
        self.case_box.clear()
        self.case_box.addItem(ALL_CASES, None)
        for g in ordered_categories(self.catalog, self.settings.value(ORDER_KEY, [])):
            self.case_box.addItem(g.name, g.id)
        i = self.case_box.findData(current)
        self.case_box.setCurrentIndex(max(i, 0))

    def _fill_doc_box(self) -> None:
        """書類の種類の一覧を、選んでいる事件類型の書類にしぼる。選んでいた書類が一覧になければ「自動」に戻す。"""
        current = self.doc_box.currentData()
        self.doc_box.clear()
        self.doc_box.addItem(AUTO_DOC, None)
        for doc_id in self.catalog.docs_for(self.case_box.currentData()):
            self.doc_box.addItem(self.catalog.doc(doc_id).name, doc_id)
        self.doc_box.view().setMinimumWidth(self.doc_box.view().sizeHintForColumn(0) + 32)
        i = self.doc_box.findData(current)
        self.doc_box.setCurrentIndex(max(i, 0))

    def _case_changed(self) -> None:
        """事件類型を変えたら、書類の一覧をしぼり、開いているファイルはすぐ選び直す（手の四角は残る）。"""
        self._fill_doc_box()
        self.reselect()

    def edit_order(self) -> None:
        dlg = OrderDialog(ordered_categories(self.catalog, self.settings.value(ORDER_KEY, [])), self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.set_category_order(dlg.order())

    def set_category_order(self, order: list[str]) -> None:
        self.settings.setValue(ORDER_KEY, list(order))
        self.settings.sync()
        self._fill_case_box()

    # --- 読み込み ---

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "白抜きにするファイル", "",
                                              "PDF・Word (*.pdf *.docx *.doc *.rtf *.odt)")
        if path:
            self.load(Path(path))

    def load(self, path: Path):
        if self._thread is not None:
            return  # 読み込み中は次を受け付けない
        self._load_token += 1
        work_dir = Path(tempfile.mkdtemp(prefix="kuronuri-work-"))
        self._run_loader(Loader(self._load_token, Path(path), work_dir, self.doc_box.currentData(),
                                self.case_box.currentData(), list(self.must_hide), self.ocr_engine,
                                self.ocr_cache), work_dir)

    def _set_busy(self, busy: bool):
        for w in (self.act_open, self.act_export, self.act_reselect, self.act_must_hide, self.act_order,
                  self.doc_box, self.case_box):
            w.setEnabled(not busy)
        self.view.editable = not busy  # 読んでいる間は四角を描けない（読み終えたら選び直すため）
        self._update_undo()

    def _run_loader(self, loader: Loader, work_dir: Path):
        dlg = QProgressDialog("読み込んでいます…", None, 0, 0, self)
        dlg.setWindowTitle(APP_TITLE)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(300)
        shown_first = {"yes": False}

        def to_dialog(i: int, n: int) -> None:
            # 1ページ目を見せたら、読み込みの画面にはもう送らない（setValue で閉じた画面がまた出るため）
            if not shown_first["yes"]:
                dlg.setMaximum(n)
                dlg.setValue(i)
                dlg.setLabelText(f"{n}ページ中{i + 1}ページ目を読んでいます")

        loader.progress.connect(to_dialog)
        loader.progress.connect(self._progress)
        loader.first.connect(lambda *_: shown_first.__setitem__("yes", True))
        loader.first.connect(dlg.close)
        loader.first.connect(lambda token, res: self._first_page(token, res, work_dir))
        thread = QThread(self)
        loader.moveToThread(thread)
        thread.started.connect(loader.run)
        loader.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        thread.finished.connect(dlg.close)
        loader.done.connect(lambda token, res, err: self._loaded(token, res, err, work_dir))
        thread.finished.connect(self._thread_done)
        self._thread, self._loader = thread, loader
        self._set_busy(True)
        thread.start()

    def _thread_done(self):
        if self._thread is not None:
            self._thread.deleteLater()
        self._thread = self._loader = None
        self._reading = None
        self._set_busy(False)
        self._update_status()

    def _progress(self, i: int, n: int) -> None:
        if self._reading is not None:
            self._reading = (i, n)
            self._update_status()

    def _first_page(self, token: int, res: Loaded, work_dir: Path) -> None:
        """1ページ目を読んだらすぐ見せる。残りのページは裏で読み続け、読み終えるまで書き出せない。"""
        if token != self._load_token:
            return
        if self._switch_to(res, work_dir):
            self._reading = (1, len(res.analysis.plans))
            self._partial_token = token
            self.go(0)

    def _loaded(self, token: int, res: Loaded | None, err: str, work_dir: Path):
        partial = self._partial_token == token
        self._partial_token = None
        if token != self._load_token or res is None:
            if partial:
                # 1ページ目だけ見せていたファイルは、途中で失敗したら閉じる（読み終えていないものを残さない）
                self._unload()
            else:
                shutil.rmtree(work_dir, ignore_errors=True)
            if token == self._load_token and err != CANCELLED:
                QMessageBox.warning(self, APP_TITLE, err or "読み込めませんでした。")
            return
        if partial:
            # 全部読んだ結果に入れ替える（同じページ・同じ拡大のまま）。読み終える前の状態には戻れないようにする
            self.analysis = res.analysis
            self.history.clear()
            self._update_undo()
            self._notify_no_ocr(res)
            self.view.refresh(self.analysis.plans[self.page])
            self._update_status()
            return
        if self._switch_to(res, work_dir):
            self.go(0)

    def _notify_no_ocr(self, res: Loaded) -> None:
        if self.ocr_engine is None and any(p.source == "none" for p in res.analysis.pdf.pages):
            QMessageBox.information(self, APP_TITLE, "文字の層がないページがありますが、OCRが入っていないので、"
                                    "そのページは自動で選べません。見せる所を手で囲んでください。")

    def _unload(self) -> None:
        """開いているファイルを閉じて、何も開いていない画面に戻す。"""
        if self._doc is not None:
            self._doc.close()
            self._doc = None
        self._clean_work_dir()
        self.analysis = self.src_pdf = self.src_name = None
        self.history.clear()
        self._update_undo()
        self.setWindowTitle(APP_TITLE)
        self.view.clear()
        self._update_status()

    def _switch_to(self, res: Loaded, work_dir: Path) -> bool:
        """読んだファイルに切り替える。開けなければ前のファイルのまま（False）。"""
        try:
            doc = open_pdf(res.src_pdf)
        except PdfError as e:
            shutil.rmtree(work_dir, ignore_errors=True)
            QMessageBox.warning(self, APP_TITLE, str(e))
            return False
        # ここで初めて新しいファイルに切り替える（失敗したときは前のファイルのまま）
        if self._doc is not None:
            self._doc.close()
        self._clean_work_dir()
        self._doc, self._work_dir = doc, work_dir
        self.src_name, self.src_pdf, self.analysis = res.src_name, res.src_pdf, res.analysis
        self.setWindowTitle(f"{APP_TITLE} - {self.src_name.name}")
        self.history.clear()  # 前のファイルの「元に戻す」は持ち越さない
        self._flash = ""
        self._sel = (self.case_box.currentData(), self.doc_box.currentData())
        if document.is_complete(res.analysis.pdf):
            self._notify_no_ocr(res)
        return True

    def _clean_work_dir(self):
        if self._work_dir is not None:
            shutil.rmtree(self._work_dir, ignore_errors=True)
            self._work_dir = None

    def closeEvent(self, e):
        if self._thread is not None:
            if self._loader is not None:
                self._loader.cancel()  # 残りのページは読まずにやめる（今読んでいるページは読み終える）
            self._thread.wait()  # 読み込みの途中で閉じても落ちないようにする
        if self._doc is not None:
            self._doc.close()
            self._doc = None
        self._clean_work_dir()  # Wordから変換したPDF（黒塗り前）を残さない
        super().closeEvent(e)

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
        if self._reading is not None:
            i, n = self._reading
            msg = (f"{len(a.plans)}ページ中{self.page + 1}ページ目　残りのページを読んでいます（{min(i + 1, n)}/{n}）。"
                   "読み終わるまで書き出せません")
        elif review:
            msg += f"　見たほうがよいページ：{', '.join(map(str, review))}"
        if self._flash:
            msg = self._flash + "　" + msg
        self.statusBar().showMessage(msg)
        self.notes.setText("\n".join(plan.notes))

    # --- 選び直し・必ず隠す語 ---

    def reselect(self, record: bool = True):
        a = self.analysis
        if not a or self._thread is not None:
            return
        before = self._state() if record else None
        doc_id = self.doc_box.currentData()
        # 初回の判定（document.analyze）と同じく1ページ目の文字も渡す。表題が同じ書類（戸籍と登記など）は項目の当たりで分けるため
        doc_type = self.catalog.doc(doc_id) if doc_id else doctypes.classify(
            document.head_text(a.pdf), self.catalog, self.case_box.currentData(),
            document.first_page_text(a.pdf))
        a.doc_type = doc_type
        a.plans = document.auto_plan(a.pdf, doc_type, self.must_hide, plans=a.plans)
        self._sel = (self.case_box.currentData(), doc_id)
        if before is not None and self._state() != before:  # 何も変わらない選び直しは覚えない（やり直しの分を消さない）
            self.history.push(before)
            self._flash = ""
            self._update_undo()
        self.go(self.page)

    def edit_must_hide(self):
        text, ok = QInputDialog.getMultiLineText(
            self, APP_TITLE, "必ず黒く塗る語（1行に1つ。保存しません）", "\n".join(self.must_hide))
        if ok:
            words = [w.strip() for w in text.splitlines() if w.strip()]
            if words == self.must_hide:
                return
            self._record()
            self.must_hide = words
            self.reselect(record=False)

    # --- 書き出し ---

    def default_export_path(self) -> Path:
        return default_export_path(self.src_name)

    def choose_export(self):
        if not self.analysis:
            return
        path, _ = QFileDialog.getSaveFileName(self, "書き出す先", str(self.default_export_path()), "PDF (*.pdf)")
        if path:
            self.export_to(Path(path))

    def export_to(self, dest: Path, quiet: bool = False) -> bool:
        if not self.analysis or self._thread is not None:
            return False
        if not document.is_complete(self.analysis.pdf):
            # 読み終えていないページ（全部黒）を書き出さない。全部のページで名前を探し終えるまで1ページ目も確かでない
            QMessageBox.warning(self, APP_TITLE, "まだ全部のページを読み終えていないので、書き出せません。")
            return False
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
