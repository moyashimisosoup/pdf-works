"""Clipped-view PDF viewer with optional normalized rectangle selection.

Images still arrive from the separate PDF process. Region selection is a
lightweight QGraphicsRectItem overlay, never a full-resolution crop on the UI thread.
"""
from __future__ import annotations
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPen, QPixmap, QTransform
from .zooming import apply_view_scale, wheel_factor
from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView


MIN_ZOOM, MAX_ZOOM = 0.2, 3.0


class PdfViewer(QGraphicsView):
    region_requested = Signal(tuple, float)
    roi_changed = Signal(tuple)
    zoom_changed = Signal(float)
    page_step = Signal(int)  # -1 previous, +1 next
    page_edge = Signal(int)  # 0 first, -1 last

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setStyleSheet("QGraphicsView { background:#FCFBF7; border:0px; }")
        self._zoom = 1.0
        self._fine_degrees = 0.0
        self._dimensions: tuple[float, float] | None = None
        self._pixitem: QGraphicsPixmapItem | None = None
        self._roi_item: QGraphicsRectItem | None = None
        self._roi: tuple[float, float, float, float] | None = None
        self._roi_selecting = False
        self._drag_start: QPointF | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(130)
        self._timer.timeout.connect(self._request_visible)
        self.horizontalScrollBar().valueChanged.connect(self._schedule)
        self.verticalScrollBar().valueChanged.connect(self._schedule)

    @property
    def zoom(self) -> float:
        return self._zoom

    @property
    def roi(self) -> tuple[float, float, float, float] | None:
        return self._roi

    def enable_roi_selection(self, enabled: bool):
        self._roi_selecting = bool(enabled)
        self._drag_start = None
        self.setDragMode(
            QGraphicsView.DragMode.NoDrag if enabled
            else QGraphicsView.DragMode.ScrollHandDrag
        )
        self.viewport().setCursor(
            Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor
        )
        self._draw_roi()

    def set_roi(self, normalized: tuple[float, float, float, float]):
        from ..core.crop import NormalizedROI
        roi = NormalizedROI(*normalized)
        self._roi = (roi.left, roi.top, roi.right, roi.bottom)
        self._draw_roi()
        self.roi_changed.emit(self._roi)

    def clear_roi(self):
        self._roi = None
        self._drag_start = None
        self._draw_roi()
        self.roi_changed.emit(())

    def set_page(self, width: float, height: float):
        self._timer.stop()
        self.scene().clear()
        self._pixitem = None
        self._roi_item = None
        self._dimensions = (width, height)
        self.scene().setSceneRect(0, 0, width, height)
        self.scene().addRect(
            QRectF(0, 0, width, height),
            QPen(QColor("#D8D0D4"), 0),
            QBrush(QColor("#FFFFFF")),
        )
        self._draw_roi()
        self._schedule()

    def reset_document(self):
        self._timer.stop()
        self.scene().clear()
        self._pixitem = None
        self._roi_item = None
        self._dimensions = None
        self._fine_degrees = 0.0
        self._roi = None
        self._drag_start = None
        self.roi_changed.emit(())

    def set_zoom(self, value: float, anchor=None):
        if not MIN_ZOOM <= value <= MAX_ZOOM:
            return
        self._zoom = value
        apply_view_scale(self, value, anchor)
        self.zoom_changed.emit(value)
        self._schedule()

    def zoom_by(self, factor: float):
        self.set_zoom(max(MIN_ZOOM, min(MAX_ZOOM, self._zoom * factor)))

    def fit_page(self):
        """Show the whole page once; later zooming is free."""
        if self._dimensions is None:
            return
        room = self.maximumViewportSize()
        width, height = self._dimensions
        value = min((room.width() - 8) / width, (room.height() - 8) / height)
        self.set_zoom(max(MIN_ZOOM, min(MAX_ZOOM, value)))

    def wheelEvent(self, event):
        if self._dimensions and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            value = max(MIN_ZOOM, min(MAX_ZOOM, self._zoom * wheel_factor(event)))
            self.set_zoom(value, anchor=event.position().toPoint())
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event):
        # Arrow keys on the paper move the view, not the document.
        directions = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                      Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if self._dimensions and event.key() in directions:
            dx, dy = directions[event.key()]
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ControlModifier else 40
            for scrollbar, delta in ((self.horizontalScrollBar(), dx),
                                      (self.verticalScrollBar(), dy)):
                scrollbar.setValue(scrollbar.value() + delta * step)
            event.accept()
            return
        if self._dimensions and not event.modifiers():
            bar = self.verticalScrollBar()
            step = {Qt.Key.Key_PageUp: -1, Qt.Key.Key_PageDown: 1}.get(event.key())
            if step is not None:
                # Scroll within the page first, then go to the next page.
                if bar.value() != (bar.maximum() if step > 0 else bar.minimum()):
                    bar.setValue(bar.value() + step * bar.pageStep())
                else:
                    self.page_step.emit(step)
                event.accept()
                return
            if event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
                self.page_edge.emit(0 if event.key() == Qt.Key.Key_Home else -1)
                event.accept()
                return
        super().keyPressEvent(event)

    def set_fine_rotation(self, degrees: float):
        """Preview deskew around page center, preserving the source pixels."""
        self._fine_degrees = float(degrees)
        self._position_pixmap()
        self._schedule()

    def _position_pixmap(self):
        if self._pixitem is None or not self._dimensions:
            return
        width, height = self._dimensions
        # Rendered clipped image location / scale from the PDF worker.
        x, y, resolution = self._render_origin
        center_x, center_y = width / 2.0, height / 2.0
        radians = math.radians(self._fine_degrees)
        c, sn = abs(math.cos(radians)), abs(math.sin(radians))
        # Match show_pdf_page(keep_proportion=True): keep the entire rotated
        # source inside the original page without cropping its corners.
        factor = min(
            width / max(0.1, width * c + height * sn),
            height / max(0.1, width * sn + height * c),
        )
        self._pixitem.setOffset(
            (x - center_x) * resolution, (y - center_y) * resolution
        )
        self._pixitem.setPos(center_x, center_y)
        self._pixitem.setScale(factor / resolution)
        self._pixitem.setRotation(self._fine_degrees)

    def _schedule(self, *args):
        if self._dimensions:
            self._timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule()

    def _request_visible(self):
        if not self._dimensions:
            return
        viewport = self.mapToScene(self.viewport().rect()).boundingRect()
        margin = 40.0 / self._zoom
        if self._fine_degrees:
            margin += max(self._dimensions) * abs(math.sin(math.radians(self._fine_degrees)))
        bounds = QRectF(0, 0, *self._dimensions)
        region = viewport.adjusted(-margin, -margin, margin, margin).intersected(bounds)
        if region.isEmpty():
            return
        budget = region.width() * region.height() * self._zoom * self._zoom
        scale = self._zoom
        if budget > 5_000_000:
            scale *= (5_000_000 / budget) ** .5
        self.region_requested.emit(
            (region.left(), region.top(), region.right(), region.bottom()), scale
        )

    def show_image(self, pixmap: QPixmap, x: float, y: float, scale: float):
        if not self._dimensions:
            return
        if self._pixitem is not None:
            self.scene().removeItem(self._pixitem)
        self._pixitem = self.scene().addPixmap(pixmap)
        self._render_origin = (x, y, scale)
        self._position_pixmap()
        self._pixitem.setZValue(1)
        self._draw_roi()

    def _draw_roi(self, rect: QRectF | None = None):
        if self._roi_item is not None:
            self.scene().removeItem(self._roi_item)
            self._roi_item = None
        if not self._dimensions:
            return
        w, h = self._dimensions
        if rect is None and self._roi is not None:
            left, top, right, bottom = self._roi
            rect = QRectF(left * w, top * h, (right - left) * w, (bottom - top) * h)
        if rect is None or rect.isEmpty():
            return
        pen = QPen(QColor("#726A95"), 1.8, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        self._roi_item = self.scene().addRect(
            rect, pen, QBrush(QColor(114, 106, 149, 38))
        )
        self._roi_item.setZValue(5)

    def _clamped_point(self, event) -> QPointF:
        w, h = self._dimensions
        pos = self.mapToScene(event.position().toPoint())
        return QPointF(min(w, max(0, pos.x())), min(h, max(0, pos.y())))

    def mousePressEvent(self, event):
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if (self._roi_selecting and self._dimensions
                and event.button() == Qt.MouseButton.LeftButton):
            p = self.mapToScene(event.position().toPoint())
            if QRectF(0, 0, *self._dimensions).contains(p):
                self._drag_start = self._clamped_point(event)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_start is not None and self._dimensions:
            p = self._clamped_point(event)
            self._draw_roi(QRectF(self._drag_start, p).normalized())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_start is not None and self._dimensions:
            origin = self._drag_start
            self._drag_start = None
            if event.button() != Qt.MouseButton.LeftButton:
                self._draw_roi()
                event.accept()
                return
            rect = QRectF(origin, self._clamped_point(event)).normalized()
            if rect.width() >= 4 and rect.height() >= 4:
                w, h = self._dimensions
                self.set_roi((
                    rect.left() / w, rect.top() / h,
                    rect.right() / w, rect.bottom() / h,
                ))
            else:
                self._draw_roi()
            event.accept()
            return
        super().mouseReleaseEvent(event)
