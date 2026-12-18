"""1ページを表示し、白抜き（明るい所）と黒塗りを重ねて見せる。ドラッグで四角を足し、右クリックで消す。"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QMenu

from ..core.geometry import area, normalize
from ..core.plan import AUTO, MANUAL, Box, PagePlan

DISPLAY_DPI = 110
MODE_KEEP = "keep"
MODE_BLACK = "black"
MIN_SIZE = 3.0  # これより小さい四角は作らない（ポイント）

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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        self.setBackgroundBrush(QColor(90, 90, 90))
        self._pix = QGraphicsPixmapItem()
        self.scene().addItem(self._pix)
        self.plan: PagePlan | None = None
        self.mode = MODE_KEEP
        self._drag_start: QPointF | None = None
        self._drag_now: QPointF | None = None
        self.setMouseTracking(True)

    # --- 表示 ---

    def show_page(self, img, plan: PagePlan) -> None:
        self.plan = plan
        self._pix.setPixmap(image_to_pixmap(img))
        self._pix.setScale(72.0 / DISPLAY_DPI)
        self.scene().setSceneRect(QRectF(0, 0, plan.width, plan.height))
        self.fit()
        self.viewport().update()

    def fit(self) -> None:
        if self.plan:
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        plan = self.plan
        if plan is None:
            return
        page = QPainterPath()
        page.addRect(QRectF(0, 0, plan.width, plan.height))
        holes = QPainterPath()
        for b in plan.keeps:
            holes.addRect(_qrect(b.rect))
        painter.fillPath(page.subtracted(holes.simplified()), QBrush(SHADE))
        for b in plan.keeps:
            painter.setPen(QPen(KEEP_MANUAL if b.source == MANUAL else KEEP_AUTO, 0.8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(_qrect(b.rect))
        for b in plan.blacks:
            painter.setPen(QPen(BLACK_EDGE_MANUAL if b.source == MANUAL else BLACK_EDGE_AUTO, 0.8))
            painter.setBrush(QBrush(QColor(0, 0, 0)))
            painter.drawRect(_qrect(b.rect))
        if self._drag_start is not None and self._drag_now is not None:
            color = KEEP_MANUAL if self.mode == MODE_KEEP else BLACK_EDGE_MANUAL
            painter.setPen(QPen(color, 1.2, Qt.PenStyle.DashLine))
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
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_start = self._drag_now = self._scene_point(e)
        elif e.button() == Qt.MouseButton.RightButton:
            self._context_menu(e)

    def mouseMoveEvent(self, e):
        if self._drag_start is not None:
            self._drag_now = self._scene_point(e)
            self.viewport().update()
            return
        if self.plan:
            box = self.box_at(self._scene_point(e))
            self.setToolTip(_describe(box) if box else "")

    def mouseReleaseEvent(self, e):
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
        target.append(Box(tuple(rect), MANUAL, "手で囲んだ"))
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


def _qrect(r) -> QRectF:
    return QRectF(r[0], r[1], r[2] - r[0], r[3] - r[1])


def _describe(box: Box) -> str:
    who = "自動" if box.source == AUTO else "手"
    return f"{who}：{box.reason}" if box.reason else who
