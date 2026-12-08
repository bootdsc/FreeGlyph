"""Entry point."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ICON = Path(__file__).resolve().parent / "icon.png"


def _taskbar_identity() -> None:
    """Own taskbar button. HEX Launcher passes HEXL_APPID; standalone runs use FreeGlyph's own."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        app_id = os.environ.get("HEXL_APPID") or "FreeGlyph.GridTypeBuilder"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def main() -> int:
    _taskbar_identity()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtWidgets import QApplication

    from .ui.main_window import MainWindow

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("FreeGlyph")
    app.setOrganizationName("FreeGlyph")
    app.setFont(QFont("Bahnschrift", 9))
    icon = os.environ.get("HEXL_ICON") or str(ICON)
    if os.path.isfile(icon):
        app.setWindowIcon(QIcon(icon))
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
