"""Windows desktop entry point; activate updates only after first UI event."""
from __future__ import annotations
import multiprocessing
import subprocess
import sys
from pathlib import Path


def _stay_here(newer) -> bool:
    """Ask before leaving a version that keeps failing to start."""
    from PySide6.QtWidgets import QMessageBox
    from . import updater
    tag = updater.MANAGED.fullmatch(newer.name)[1]
    box = QMessageBox(QMessageBox.Icon.Warning, "新しい版を起動できません",
                      f"新しい版（{tag}）は、続けて起動に失敗しました。\n"
                      f"いま起動した版（{updater.CURRENT}）で起動できます。"
                      "設定とPDFは変わりません。")
    here = box.addButton("この版で起動", QMessageBox.ButtonRole.AcceptRole)
    again = box.addButton("新しい版をもう一度試す", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(here)
    box.setEscapeButton(here)
    box.exec()
    return box.clickedButton() is not again


def main() -> int:
    multiprocessing.freeze_support()
    from . import updater
    from PySide6.QtWidgets import QApplication, QMessageBox, QLabel
    from PySide6.QtCore import QSettings, QTimer

    from .shell_identity import set_app_id
    args = sys.argv[1:]
    if args and args[0] == '--smart-align-smoke-builtin':
        if len(args) != 3:
            return 2
        from .core.smart_align.model_assets import bundled_model
        from .core.smart_align.packaged_smoke import smoke_model
        model = bundled_model()
        if not model:
            return 9
        return smoke_model(model, *args[1:], require_builtin=True)
    if args and args[0] == '--smart-align-smoke-model':
        if len(args) != 4:
            return 2
        from .core.smart_align.packaged_smoke import smoke_model
        return smoke_model(*args[1:])
    try:
        identity_ok = set_app_id()
    except (OSError, AttributeError):
        identity_ok = False
    app = QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    from PySide6.QtGui import QIcon
    icon = QIcon(str(Path(__file__).resolve().parent / "resources" / "icons" / "pdfworks.ico"))
    if (icon.isNull() or icon.pixmap(32, 32).isNull()) and getattr(sys, "frozen", False):
        return 7
    app.setWindowIcon(icon)
    if args and args[0] == "--update-smoke":
        if not identity_ok:
            return 8
        if args != ["--update-smoke", updater.CURRENT]:
            return 2
        import pymupdf as fitz
        from .ui.editor_window import EditWindow
        if getattr(sys, "frozen", False):
            import cv2, numpy, onnxruntime
            from .ui.smart_align_dialog import SmartAlignDialog
            from .core.smart_align.model_assets import bundled_model
            if not bundled_model():
                return 9
            from .ui.button_theme import _CHECK_IMAGE
            from PySide6.QtGui import QImage
            check = QImage(_CHECK_IMAGE)
            if check.width() != 16 or check.height() != 16:
                return 9
            trial = SmartAlignDialog(None)
            trial.close()
            import os
            if os.environ.get('PDFWORKS_VERIFY_SYSTEM_RUNTIME') == '1':
                from .core.smart_align.system_runtime_probe import verify_loaded_runtime
                verify_loaded_runtime()
        with fitz.open() as document:
            document.new_page().insert_text((30, 30), "PDF Works smoke")
            if not document[0].get_text().strip():
                return 3
        # Import and exercise the packaged print backend using PDF output only.
        # Never send a job to the default physical printer during update smoke.
        from tempfile import TemporaryDirectory
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtPrintSupport import QPrinter
        from .ui.print_dialog import draw_print_page, layout_rects
        from .ui.output_dialog import OutputDialog
        from .ui.process_dialog import ProcessDialog
        from .core.printing import placement
        with TemporaryDirectory(prefix="pdfworks-smoke-") as tmp:
            target = Path(tmp) / "print.pdf"
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(str(target))
            printer.setResolution(300)
            printer.setFullPage(False)
            _, area = layout_rects(printer)
            rect = placement((72,72),(area.width(),area.height()),"actual")
            image = QImage(300,300,QImage.Format.Format_RGB32)
            image.fill(Qt.GlobalColor.black)
            painter = QPainter()
            if not painter.begin(printer):
                return 4
            try:
                draw_print_page(painter,printer,rect,image)
            finally:
                ok=painter.end()
            if not ok or not target.is_file():
                return 5
            with fitz.open(target) as printed:
                if len(printed)!=1:
                    return 6
        probe = QLabel("PDF Works smoke")
        probe.show()
        QTimer.singleShot(100, app.quit)
        return app.exec()

    activated = False
    managed = None
    instance = None
    if updater.available():
        try:
            base = updater.root()
            here = Path(sys.executable).absolute().parent
            if args:
                managed = updater.managed_location(base, here, updater.CURRENT)
                if len(args) != 2 or args[0] != "--update-activate" or managed is None:
                    raise ValueError("更新起動条件が不正です")
                updater.wait_for_exit(int(args[1]))
                active = updater.read_pointer(base, "active.txt")
                if active and updater.version(updater.MANAGED.fullmatch(active.name)[1]) >= updater.version(updater.CURRENT):
                    raise ValueError("同じ版または新版が既に有効です")
                activated = True
            else:
                managed, newer = updater.startup_versions(base, here, updater.CURRENT)
                if newer is not None and updater.hand_over(base, newer, _stay_here):
                    return 0
            instance = updater.acquire_instance()
            if not instance:
                if managed is not None:
                    updater.clear_start(base)
                QMessageBox.information(None, "PDF Works", "既にPDF Worksが起動しています。")
                return 0
        except Exception as exc:
            QMessageBox.warning(None, "更新起動エラー", str(exc))
            return 1

    from .ui.editor_window import EditWindow
    from .ui.typography import load_local_fonts, font_for_preset
    settings = QSettings("pdf-works", "desktop")
    chosen = "standard"
    load_local_fonts(chosen)
    app.setFont(font_for_preset(chosen))
    window = EditWindow()
    window.setWindowIcon(icon)
    window.show()
    if managed is not None:
        # A window that has answered events for a while counts as started.
        QTimer.singleShot(5000, lambda: updater.clear_start(updater.root()))
    if activated:
        def commit():
            try:
                updater.write_pointer(updater.root(), "active.txt", managed)
            except Exception as exc:
                QMessageBox.warning(window, "更新切替エラー", str(exc))
        QTimer.singleShot(0, commit)
    result = app.exec()
    if result == 0 and managed is not None:
        updater.clear_start(updater.root())
    target = window.update_target
    if target is not None:
        try:
            updater.launch(target, activate=True)
        except Exception as exc:
            QMessageBox.warning(None, "新版を起動できません", str(exc))
            return 1
    elif result == 0 and managed is not None:
        # No cleanup before the new version has completed a normal session.
        try:
            keep = int(settings.value("update_keep_previous", 1))
            from .shell_identity import protected_targets
            base = updater.root()
            updater.clean_old(base, managed, keep=keep, protected=protected_targets(base))
        except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
            pass
    return result


if __name__ == "__main__":
    raise SystemExit(main())
