"""1ページを表示し、白抜き（明るい所）と黒塗りを重ねて見せる。

- ドラッグで四角を足し、右クリックで消す。
- 四角の枠の線（辺や角）をドラッグすると、上下左右の幅を変えられる。白抜きを描くときは白抜きの、
  黒塗りを描くときは黒塗りの枠だけをつかむ。自動の四角を直すと手の四角になる。
  自動の黒塗り（氏名など）は広げられるが、狭くはしない（見せたいときは右クリックで消す）。
- ホイールで拡大・縮小（マウスの所を中心に）。真ん中のボタンでドラッグすると動かせる。
"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QMenu

from ..core.geometry import area, normalize
from ..core.plan import AUTO, MANUAL, Box, PagePlan

DISPLAY_DPI = 110
MODE_KEEP = "keep"
MODE_BLACK = "black"
MIN_SIZE = 3.0  # これより小さい四角は作らない（ポイント）
EDGE_PX = 7  # 辺をつかめる幅（画面のピクセル。拡大しても同じ）。四角の内側は、四角の幅・高さの4分の1までに抑える
DRAG_START_PX = 3  # これだけ動かしてから幅を変え始める（クリックの手ぶれで変わらないように）
PEN_PX = 2.0  # 枠の線の太さ（画面のピクセル。老眼でも見えるように太め）
ZOOM_STEP = 1.25
ZOOM_MAX = 8.0  # ページ全体を表示したときの何倍まで拡大するか

SHADE = QColor(0, 0, 0, 200)
KEEP_AUTO = QColor(40, 120, 230)
KEEP_MANUAL = QColor(30, 170, 80)
BLACK_EDGE_AUTO = QColor(220, 50, 50)
BLACK_EDGE_MANUAL = QColor(240, 150, 20)


def image_to_pixmap(img) -> QPixmap:
    h, w = img.shape[:2]
    qimg = QImage(img.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(qimg)


class PageView(QGraphicsView):
    changed = pyqtSignal()
    before_change = pyqtSignal()  # 四角を描く・消す・幅を変える直前（元に戻すための状態を覚える）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        self.setBackgroundBrush(QColor(90, 90, 90))
        self._pix = QGraphicsPixmapItem()
        self.scene().addItem(self._pix)
        self.plan: PagePlan | None = None
        self.mode = MODE_KEEP
        self.editable = True  # False のあいだは見るだけ（拡大・移動はできる。四角は描けない・消せない）
        self._drag_start: QPointF | None = None
        self._drag_now: QPointF | None = None
        # 直している四角：（四角、つかんだ辺 "l" "r" "t" "b" の組み合わせ、押した所（シーン）、押した所（画面）、元の四角）
        self._resizing: tuple | None = None
        self._resize_started = False  # 実際に幅を変え始めたか（押しただけなら元に戻す記録を作らない）
        self._pan_from: QPoint | None = None
        self.zoom = 1.0  # ページ全体を表示したときを 1 とする
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setMouseTracking(True)

    # --- 表示 ---

    def show_page(self, img, plan: PagePlan) -> None:
        self.plan = plan
        self._resizing = None
        self._drag_start = self._drag_now = None
        self._pix.setPixmap(image_to_pixmap(img))
        self._pix.setScale(72.0 / DISPLAY_DPI)
        self.scene().setSceneRect(QRectF(0, 0, plan.width, plan.height))
        self.fit()
        self.viewport().update()

    def clear(self) -> None:
        """何も表示しない（開いていたファイルを閉じたとき）。"""
        self.plan = None
        self._resizing = None
        self._drag_start = self._drag_now = None
        self._pix.setPixmap(QPixmap())
        self.viewport().update()

    def refresh(self, plan: PagePlan) -> None:
        """同じページの四角だけを入れ替えて描き直す（拡大や表示の場所はそのまま）。"""
        self.plan = plan
        self._resizing = None
        self._drag_start = self._drag_now = None
        self.viewport().update()

    def fit(self) -> None:
        """ページ全体が入る大きさにする（拡大を元に戻す）。"""
        if self.plan:
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            self.zoom = 1.0

    def set_zoom(self, z: float) -> None:
        """ページ全体を表示したときの z 倍にする（1〜ZOOM_MAX）。"""
        if self.plan is None:
            return
        z = min(max(z, 1.0), ZOOM_MAX)
        if z == 1.0:
            self.fit()
            return
        f = z / self.zoom
        self.scale(f, f)
        self.zoom = z

    def zoom_in(self) -> None:
        self.set_zoom(self.zoom * ZOOM_STEP)

    def zoom_out(self) -> None:
        self.set_zoom(self.zoom / ZOOM_STEP)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.zoom == 1.0:
            self.fit()

    def wheelEvent(self, e):
        if self.plan is None:
            return
        steps = e.angleDelta().y() / 120
        if steps:
            self.set_zoom(self.zoom * (ZOOM_STEP ** steps))
        e.accept()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        plan = self.plan
        if plan is None:
            return
        painter.fillPath(shade_path(plan), QBrush(SHADE))
        for b in plan.keeps:
            painter.setPen(_pen(KEEP_MANUAL if b.source == MANUAL else KEEP_AUTO))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(_qrect(b.rect))
        for b in plan.blacks:
            painter.setPen(_pen(BLACK_EDGE_MANUAL if b.source == MANUAL else BLACK_EDGE_AUTO))
            painter.setBrush(QBrush(QColor(0, 0, 0)))
            painter.drawRect(_qrect(b.rect))
        if self._drag_start is not None and self._drag_now is not None:
            color = KEEP_MANUAL if self.mode == MODE_KEEP else BLACK_EDGE_MANUAL
            painter.setPen(_pen(color, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(self._drag_start, self._drag_now).normalized())

    # --- 操作 ---

    def _scene_point(self, e) -> QPointF:
        p = self.mapToScene(e.position().toPoint())
        if self.plan:
            p.setX(min(max(p.x(), 0.0), self.plan.width))
            p.setY(min(max(p.y(), 0.0), self.plan.height))
        return p

    def mousePressEvent(self, e):
        if self.plan is None:
            return
        if not self.editable and e.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            return
        if e.button() == Qt.MouseButton.LeftButton:
            p = self._scene_point(e)
            hit = self.edge_at(p)
            if hit:
                box, edges = hit
                self._resizing = (box, edges, p, e.position().toPoint(), box.rect)
                self._resize_started = False
                return
            self._drag_start = self._drag_now = self._scene_point(e)
        elif e.button() == Qt.MouseButton.MiddleButton:
            self._pan_from = e.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        elif e.button() == Qt.MouseButton.RightButton:
            self._context_menu(e)

    def mouseMoveEvent(self, e):
        if self._pan_from is not None:
            d = e.position().toPoint() - self._pan_from
            self._pan_from = e.position().toPoint()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            return
        if self._resizing is not None:
            box, edges, start, start_px, orig = self._resizing
            if (e.position().toPoint() - start_px).manhattanLength() < DRAG_START_PX:
                return
            if not self._resize_started:
                self._resize_started = True
                self.before_change.emit()
            p = self._scene_point(e)
            self.resize_box(box, edges, p.x() - start.x(), p.y() - start.y(), orig=orig, emit=False)
            return
        if self._drag_start is not None:
            self._drag_now = self._scene_point(e)
            self.viewport().update()
            return
        if self.plan:
            p = self._scene_point(e)
            hit = self.edge_at(p)
            self.viewport().setCursor(_EDGE_CURSOR.get(hit[1], Qt.CursorShape.CrossCursor) if hit
                                      else Qt.CursorShape.CrossCursor)
            box = hit[0] if hit else self.box_at(p)
            tip = _describe(box) if box else ""
            if hit:
                tip += "（辺をドラッグすると幅を変えられます）"
            self.setToolTip(tip)

    def mouseReleaseEvent(self, e):
        if self._pan_from is not None and e.button() == Qt.MouseButton.MiddleButton:
            self._pan_from = None
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
            return
        if self._resizing is not None:
            self._resizing = None
            if self._resize_started:
                self.changed.emit()
            self.viewport().update()
            return
        if self._drag_start is None or self.plan is None:
            return
        r = normalize((self._drag_start.x(), self._drag_start.y(), self._scene_point(e).x(), self._scene_point(e).y()))
        self._drag_start = self._drag_now = None
        if r[2] - r[0] >= MIN_SIZE and r[3] - r[1] >= MIN_SIZE:
            self.add_box(r)
        self.viewport().update()

    def add_box(self, rect, mode: str | None = None) -> None:
        mode = mode or self.mode
        target = self.plan.keeps if mode == MODE_KEEP else self.plan.blacks
        self.before_change.emit()
        target.append(Box(tuple(rect), MANUAL, "手で囲んだ"))
        self.changed.emit()

    def edge_at(self, p: QPointF) -> tuple[Box, str] | None:
        """その場所でつかめる四角の辺（いま描いている側の四角だけ、小さい四角を先に）。辺は "l" "r" "t" "b" の組み合わせ。"""
        if self.plan is None:
            return None
        scale = self.transform().m11() or 1.0
        group = self.plan.keeps if self.mode == MODE_KEEP else self.plan.blacks
        return edge_hit((group,), p.x(), p.y(), EDGE_PX / scale)

    def resize_box(self, box: Box, edges: str, dx: float, dy: float, orig=None, emit: bool = True) -> None:
        """box のつかんだ辺を、元の四角（orig）から (dx, dy) だけ動かす。自動の四角を直したら手の四角にする
        （選び直しで消えないように）。自動の黒塗りは、手の四角になってからも、元の黒塗りより狭くしない
        （box.min_rect。何度直しても名前が見えないように）。"""
        if emit:  # 1回だけの呼び出し（マウスのドラッグでは、動かし始めたときに覚える）
            self.before_change.emit()
        if box.source == AUTO and any(b is box for b in self.plan.blacks) and box.min_rect is None:
            box.min_rect = box.rect
        orig = orig or box.rect
        r = moved_rect(orig, edges, dx, dy, self.plan.width, self.plan.height)
        if box.min_rect is not None:
            m = box.min_rect
            r = (min(r[0], m[0]), min(r[1], m[1]), max(r[2], m[2]), max(r[3], m[3]))
        box.rect = r
        if box.source != MANUAL:
            box.source = MANUAL
            box.reason = f"手で直した（{box.reason}）" if box.reason else "手で直した"
        self.viewport().update()
        if emit:
            self.changed.emit()

    def box_at(self, p: QPointF) -> Box | None:
        """その場所にある一番小さい四角（黒塗りを先に見る）。"""
        x, y = p.x(), p.y()
        for group in (self.plan.blacks, self.plan.keeps):
            hits = [b for b in group if b.rect[0] <= x <= b.rect[2] and b.rect[1] <= y <= b.rect[3]]
            if hits:
                return min(hits, key=lambda b: area(b.rect))
        return None

    def remove_box(self, box: Box) -> None:
        self.before_change.emit()
        for group in (self.plan.blacks, self.plan.keeps):
            if any(b is box for b in group):
                group[:] = [b for b in group if b is not box]
        self.changed.emit()
        self.viewport().update()

    def _context_menu(self, e) -> None:
        box = self.box_at(self._scene_point(e))
        if box is None:
            return
        menu = QMenu(self)
        kind = "黒塗り" if box in self.plan.blacks else "白抜き"
        act = menu.addAction(f"この{kind}を消す")
        if menu.exec(e.globalPosition().toPoint()) is act:
            self.remove_box(box)


def shade_path(plan: PagePlan) -> QPainterPath:
    """黒く覆う所（ページから白抜きを除いた所）。白抜きが重なった所も白のまま（重なりで暗くしない）。"""
    page = QPainterPath()
    page.addRect(QRectF(0, 0, plan.width, plan.height))
    holes = QPainterPath()
    holes.setFillRule(Qt.FillRule.WindingFill)  # 既定の OddEven だと、二重に重なった所が穴でなくなる
    for b in plan.keeps:
        holes.addRect(_qrect(b.rect))
    return page.subtracted(holes.simplified())


def _near(v: float, edge: float, inward: float, tol: float, inside_dir: int) -> bool:
    """v が辺 edge の近くか。外側は tol まで、内側（inside_dir の向き）は inward までに抑える。"""
    d = (v - edge) * inside_dir
    return -tol <= d <= inward


def edge_hit(groups, x: float, y: float, tol: float) -> tuple[Box, str] | None:
    """(x, y) の近くにある四角の辺。groups の順に見て、同じ組の中では小さい四角を先にする。

    四角の内側でつかめるのは、辺から tol と幅・高さの4分の1の小さいほうまで（小さい黒塗りの真ん中を
    押したら辺をつかんでしまう、ということがないように）。
    """
    for group in groups:
        found = []
        for b in group:
            x0, y0, x1, y1 = b.rect
            if not (x0 - tol <= x <= x1 + tol and y0 - tol <= y <= y1 + tol):
                continue
            in_x = min(tol, (x1 - x0) / 4)
            in_y = min(tol, (y1 - y0) / 4)
            edges = ""
            if _near(x, x0, in_x, tol, 1):
                edges += "l"
            elif _near(x, x1, in_x, tol, -1):
                edges += "r"
            if _near(y, y0, in_y, tol, 1):
                edges += "t"
            elif _near(y, y1, in_y, tol, -1):
                edges += "b"
            if edges:
                found.append((area(b.rect), b, edges))
        if found:
            _, b, edges = min(found, key=lambda t: t[0])
            return b, edges
    return None


def moved_rect(rect, edges: str, dx: float, dy: float, width: float, height: float):
    """rect のつかんだ辺を (dx, dy) だけ動かした四角（辺はカーソルの所へ飛ばず、動かした分だけ動く）。
    ページの外には出さず、MIN_SIZE より小さくしない。"""
    x0, y0, x1, y1 = rect

    def cx(v):
        return min(max(v, 0.0), width)

    def cy(v):
        return min(max(v, 0.0), height)

    if "l" in edges:
        x0 = min(cx(x0 + dx), x1 - MIN_SIZE)
    if "r" in edges:
        x1 = max(cx(x1 + dx), x0 + MIN_SIZE)
    if "t" in edges:
        y0 = min(cy(y0 + dy), y1 - MIN_SIZE)
    if "b" in edges:
        y1 = max(cy(y1 + dy), y0 + MIN_SIZE)
    return (x0, y0, x1, y1)


_EDGE_CURSOR = {
    "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
    "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
    "lt": Qt.CursorShape.SizeFDiagCursor, "rb": Qt.CursorShape.SizeFDiagCursor,
    "rt": Qt.CursorShape.SizeBDiagCursor, "lb": Qt.CursorShape.SizeBDiagCursor,
}


def _pen(color: QColor, style=Qt.PenStyle.SolidLine) -> QPen:
    pen = QPen(color, PEN_PX, style)
    pen.setCosmetic(True)  # 拡大しても線の太さは画面のピクセルで同じ
    return pen


def _qrect(r) -> QRectF:
    return QRectF(r[0], r[1], r[2] - r[0], r[3] - r[1])


def _describe(box: Box) -> str:
    who = "自動" if box.source == AUTO else "手"
    return f"{who}：{box.reason}" if box.reason else who
