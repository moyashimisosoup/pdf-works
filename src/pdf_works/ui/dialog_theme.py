"""Shared, native-window dialog polish. No custom title bar or PDF work."""
from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFormLayout, QFrame, QScrollArea
from .button_theme import BUTTON_STYLE, DIALOG_STYLE
from .theme import COMBO_STYLE
from .window_chrome import apply_native_chrome


class SettingsScroll(QScrollArea):
    """Let settings scroll on a small display while the buttons stay visible."""

    def __init__(self, content, minimum_height=120, viewport=None):
        super().__init__()
        if viewport is not None:
            self.setViewport(viewport)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumHeight(minimum_height)
        self.setWidget(content)
        content.installEventFilter(self)
        self._fit_width()

    def _fit_width(self):
        self.setMinimumWidth(self.widget().minimumSizeHint().width()
                             + self.verticalScrollBar().sizeHint().width())

    def sizeHint(self):
        hint = self.widget().sizeHint()
        hint.setWidth(hint.width() + self.verticalScrollBar().sizeHint().width())
        return hint

    def eventFilter(self, watched, event):
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self._fit_width()
        return super().eventFilter(watched, event)


def fit_to_screen(window):
    """Shrink a window that is larger than the usable part of its display."""
    screen = window.screen()
    if screen is None or window.isMaximized() or window.isFullScreen():
        return
    area = screen.availableGeometry()
    frame = window.frameGeometry()
    extra_width = max(0, frame.width() - window.width())
    extra_height = max(32, frame.height() - window.height())
    width = min(window.width(), area.width() - extra_width)
    height = min(window.height(), area.height() - extra_height)
    if (width, height) != (window.width(), window.height()):
        window.resize(width, height)
        window.move(area.x() + max(0, (area.width() - width - extra_width) // 2), area.y())


class _NativeCaption(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Show:
            fit_to_screen(watched)
            if QApplication.platformName() == "windows":
                apply_native_chrome(watched)
        return False


def polish_dialog(dialog, root, *forms, primary=None, buttons=None, action=None):
    dialog.setStyleSheet(dialog.styleSheet() + BUTTON_STYLE + COMBO_STYLE + DIALOG_STYLE)
    root.setContentsMargins(16, 14, 16, 14)
    root.setSpacing(10)
    for form in forms:
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(7)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    if buttons is not None:
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if ok is not None:
            if action:
                ok.setText(action)
            primary = ok
        if cancel is not None:
            cancel.setText("キャンセル")
    if primary is not None:
        primary.setObjectName("primary")
    caption = _NativeCaption(dialog)
    dialog.installEventFilter(caption)
    dialog._soft_caption = caption
