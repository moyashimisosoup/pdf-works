"""Zoomable A-over-B preview with A-only mouse dragging.

The rendered first pages are display-only bitmaps. Geometry is kept in PDF
points, so dragging updates the exact millimeter offsets used by PDF export.
No PDF file is ever opened from the GUI thread.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QImage, QPixmap, QTransform
from .zooming import apply_view_scale, wheel_factor
from PySide6.QtWidgets import (
    QFrame, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView,
)

POINTS_PER_MM = 72.0 / 25.4


class AlignmentCanvas(QGraphicsView):
    """B stays fixed while a draggable A layer follows the millimeter inputs."""

    moved_mm = Signal(float, float)
    drag_started = Signal()
    dragged_mm = Signal(float, float)
    zoom_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(Qt.GlobalColor.white)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse
        )
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setMinimumSize(200, 210)
        self.setStyleSheet(
            "QGraphicsView { background:#FFFFFF;"
            " border:1px solid #D8D0D4; border-radius:10px; }"
        )
        self._b_item: QGraphicsPixmapItem | None = None
        self._a_item: QGraphicsPixmapItem | None = None
        self._reference_size: tuple[float, float] | None = None
        self._zoom = 1.0
        self._drag_from = None
        self._pan_from = None
        self._space_down = False

    def pixmap(self) -> QPixmap:
        """Convenience for existing Qt preview checks."""
        return self._b_item.pixmap() if self._b_item else QPixmap()

    def set_pages(
        self,
        source: QImage,
        reference: QImage,
        reference_size: tuple[float, float],
    ):
        self.scene().clear()
        self._drag_from = None
        self._pan_from = None
        self._reference_size = reference_size
        self._b_item = self.scene().addPixmap(QPixmap.fromImage(reference))
        self._a_item = self.scene().addPixmap(QPixmap.fromImage(source))
        self._b_item.setZValue(0)
        self._a_item.setZValue(1)
        self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        self._b_item.setTransformationMode(
            Qt.TransformationMode.SmoothTransformation
        )
        self._a_item.setTransformationMode(
            Qt.TransformationMode.SmoothTransformation
        )
        self.setSceneRect(QRectF(0, 0, reference.width(), reference.height()))
        self._fit_zoom(reset_center=True)

    def replace_images(self, source, reference):
        """Refresh bitmap resolution, retaining the paper coordinate system."""
        if self._b_item is None or self._a_item is None:
            return
        scene = self.sceneRect()
        self._b_item.setPixmap(QPixmap.fromImage(reference))
        self._b_item.setTransform(QTransform.fromScale(
            scene.width() / reference.width(), scene.height() / reference.height()))
        self._a_item.setPixmap(QPixmap.fromImage(source))
        # The dialog re-applies the same placement synchronously.

    def clear_pages(self):
        self.scene().clear()
        self._b_item = None
        self._a_item = None
        self._reference_size = None
        self._drag_from = None
        self._pan_from = None
        self._space_down = False
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)

    @property
    def zoom_percent(self):
        return self._zoom * 100.0

    def set_zoom_percent(self, percent: float, anchor=None):
        self._zoom = max(0.5, min(6.0, float(percent) / 100.0))
        self._fit_zoom(anchor=anchor)
        self.zoom_changed.emit(self.zoom_percent)

    def _fit_zoom(self, *, reset_center=False, anchor=None, centre=None):
        if self._b_item is None:
            return
        scene = self.sceneRect()
        if scene.width() <= 0 or scene.height() <= 0:
            return
        # Use scrollbar-independent viewport bounds, avoiding fit oscillation.
        viewport = self.maximumViewportSize()
        fit = min((viewport.width() - 12) / scene.width(),
                  (viewport.height() - 12) / scene.height())
        apply_view_scale(
            self, max(0.01, fit * self._zoom), anchor,
            centre=scene.center() if reset_center else centre,
        )

    def wheelEvent(self, event):
        if self._b_item is not None and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.set_zoom_percent(self.zoom_percent * wheel_factor(event),
                                  anchor=event.position().toPoint())
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event):
        directions = {
            Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1),
        }
        if self._a_item is not None and event.key() in directions:
            modifiers = event.modifiers()
            step = (0.01 if modifiers & Qt.KeyboardModifier.ControlModifier
                    else 1.0 if modifiers & Qt.KeyboardModifier.ShiftModifier else 0.1)
            dx, dy = directions[event.key()]
            self.moved_mm.emit(dx * step, dy * step)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Space and self._a_item is not None:
            self._space_down = True
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self._space_down = False
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self._space_down = False
        self._drag_from = None
        self._pan_from = None
        self.viewport().setCursor(Qt.CursorShape.OpenHandCursor if self._a_item is not None
                                  else Qt.CursorShape.ArrowCursor)
        super().focusOutEvent(event)

    def set_opacity_percent(self, percent: int):
        if self._a_item is not None:
            self._a_item.setOpacity(max(0.1, min(0.9, percent / 100.0)))

    def set_placement(self, pdf_rect: tuple[float, float, float, float]):
        """Position A to the same geometry that the PDF exporter will use."""
        if not self._a_item or not self._b_item or not self._reference_size:
            return
        rw, rh = self._reference_size
        scene = self.sceneRect()
        x0, y0, x1, y1 = pdf_rect
        xscale = scene.width() / rw
        yscale = scene.height() / rh
        source = self._a_item.pixmap()
        if source.isNull():
            return
        self._a_item.setTransform(
            QTransform.fromScale(
                (x1 - x0) * xscale / source.width(),
                (y1 - y0) * yscale / source.height(),
            )
        )
        self._a_item.setPos(x0 * xscale, y0 * yscale)

    def mousePressEvent(self, event):
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if self._a_item is not None and (
            event.button() == Qt.MouseButton.MiddleButton or
            (event.button() == Qt.MouseButton.LeftButton and self._space_down)
        ):
            self._pan_from = event.position()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._a_item is not None:
            pos = self.mapToScene(event.position().toPoint())
            if self._a_item.sceneBoundingRect().contains(pos):
                self._drag_from = pos
                self.drag_started.emit()
                self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pan_from is not None:
            delta = event.position() - self._pan_from
            self._pan_from = event.position()
            for scrollbar, amount in ((self.horizontalScrollBar(), delta.x()),
                                      (self.verticalScrollBar(), delta.y())):
                scrollbar.setValue(scrollbar.value() - round(amount))
            event.accept()
            return
        if self._drag_from is not None and self._reference_size:
            # Compute cumulative displacement from mouse-down, not each
            # rounded spinbox value; tiny mouse moves are not lost.
            here = self.mapToScene(event.position().toPoint())
            change = here - self._drag_from
            bounds = self.sceneRect()
            dx = change.x() * self._reference_size[0] / bounds.width() / POINTS_PER_MM
            dy = change.y() * self._reference_size[1] / bounds.height() / POINTS_PER_MM
            self.dragged_mm.emit(dx, dy)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._pan_from is not None or self._drag_from is not None:
            self._pan_from = None
            self._drag_from = None
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event):
        centre = self.mapToScene(self.viewport().rect().center())
        super().resizeEvent(event)
        if self._b_item is not None:
            self._fit_zoom(centre=centre)
