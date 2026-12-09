"""Shared, native-window dialog polish. No custom title bar or PDF work."""
from PySide6.QtCore import QObject, QEvent
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFormLayout
from .button_theme import BUTTON_STYLE, DIALOG_STYLE
from .theme import COMBO_STYLE
from .window_chrome import apply_native_chrome


class _NativeCaption(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Show and QApplication.platformName() == "windows":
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
