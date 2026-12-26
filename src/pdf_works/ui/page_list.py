"""Page thumbnails that can be dragged to a new position.

The list never moves its own rows.  It reports the insertion point and the
edit session reorders the pages, so one drag is one undo step.
"""
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QPainter, QPixmap
from PySide6.QtWidgets import QListView, QListWidget

ACCENT = QColor("#726A95")


class PageList(QListWidget):
    pages_dropped = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.can_drag = lambda: False
        self._insert_at = None
        self.enable_page_drag()

    def enable_page_drag(self):
        """Changing the view mode turns dragging off in Qt; call this again."""
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(False)

    def insertion_row(self, pos: QPoint) -> int:
        """Row before which pages dropped at this viewport position belong."""
        icons = self.viewMode() == QListView.ViewMode.IconMode
        # Look slightly to the left of (or above) a gap between two pages.
        for back in range(0, max(200, self.gridSize().width()) if icons else 24, 6):
            probe = QPoint(pos.x() - back, pos.y()) if icons else QPoint(pos.x(), pos.y() - back)
            index = self.indexAt(probe)
            if index.isValid():
                rect = self.visualRect(index)
                after = (pos.x() > rect.center().x() if icons else pos.y() > rect.center().y())
                return index.row() + int(after)
        if not self.count() or pos.y() > self.visualItemRect(self.item(self.count() - 1)).top():
            return self.count()
        for ahead in range(6, 60, 6):
            index = self.indexAt(QPoint(pos.x() + ahead, pos.y()) if icons
                                 else QPoint(pos.x(), pos.y() + ahead))
            if index.isValid():
                return index.row()
        return 0

    def startDrag(self, actions):
        items = self.selectedItems()
        if not items or not self.can_drag():
            return
        drag = QDrag(self)
        drag.setMimeData(self.mimeData(items))
        drag.setPixmap(self._badge(f"{len(items)}ページを移動"))
        drag.setHotSpot(QPoint(-12, -8))
        drag.exec(Qt.DropAction.MoveAction)
        self._show_insertion(None)

    def _badge(self, text):
        metrics = self.fontMetrics()
        width, height = metrics.horizontalAdvance(text) + 20, metrics.height() + 10
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(round(width * ratio), round(height * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(ACCENT)
        painter = QPainter(pixmap)
        painter.setFont(self.font())
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(QRect(0, 0, width, height), Qt.AlignmentFlag.AlignCenter, text)
        painter.end()
        return pixmap

    def _show_insertion(self, row):
        if row != self._insert_at:
            self._insert_at = row
            self.viewport().update()

    def _own_drag(self, event):
        return event.source() is self and self.can_drag()

    # PDF files dropped here are ignored so that the window receives them.
    def dragEnterEvent(self, event):
        if self._own_drag(event):
            super().dragEnterEvent(event)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._own_drag(event):
            super().dragMoveEvent(event)  # Scrolls near the edges.
            event.acceptProposedAction()
            self._show_insertion(self.insertion_row(event.position().toPoint()))
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        super().dragLeaveEvent(event)
        self._show_insertion(None)

    def dropEvent(self, event):
        self._show_insertion(None)
        if not self._own_drag(event):
            event.ignore()
            return
        row = self.insertion_row(event.position().toPoint())
        event.acceptProposedAction()
        self.stopAutoScroll()
        self.setState(QListWidget.State.NoState)
        self.pages_dropped.emit(row)

    def paintEvent(self, event):
        super().paintEvent(event)
        row = self._insert_at
        if row is None or not self.count():
            return
        end = row >= self.count()
        rect = self.visualItemRect(self.item(self.count() - 1 if end else row))
        if self.viewMode() == QListView.ViewMode.IconMode:
            line = QRect(rect.right() if end else rect.left() - 2, rect.top(), 3, rect.height())
        else:
            line = QRect(rect.left(), rect.bottom() if end else rect.top() - 2, rect.width(), 3)
        painter = QPainter(self.viewport())
        painter.fillRect(line, ACCENT)
        painter.end()
