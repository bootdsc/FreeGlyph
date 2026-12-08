"""Build a standalone Windows FreeGlyph.exe (no Python needed to run it).

    pip install pyinstaller
    python tools/build_exe.py

The result is dist/FreeGlyph.exe.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Qt modules the app never touches; leaving them out keeps the exe small
UNUSED = ["QtWebEngineCore", "QtWebEngineWidgets", "QtWebEngineQuick", "QtWebChannel", "QtWebSockets",
          "QtQml", "QtQuick", "QtQuick3D", "QtQuickWidgets", "QtQuickControls2", "QtPdf", "QtPdfWidgets",
          "QtMultimedia", "QtMultimediaWidgets", "Qt3DCore", "Qt3DRender", "QtCharts", "QtDataVisualization",
          "QtGraphs", "QtBluetooth", "QtNfc", "QtPositioning", "QtLocation", "QtSensors", "QtSerialPort",
          "QtSql", "QtTest", "QtDesigner", "QtHelp", "QtOpenGL", "QtOpenGLWidgets", "QtNetwork",
          "QtRemoteObjects", "QtScxml", "QtStateMachine", "QtTextToSpeech", "QtSpatialAudio", "QtHttpServer",
          "QtDBus", "QtConcurrent", "QtXml", "QtUiTools", "QtSvgWidgets"]


def main() -> int:
    os.chdir(ROOT)
    os.makedirs("build", exist_ok=True)
    ico = os.path.join(ROOT, "build", "freeglyph.ico")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage
    app = QGuiApplication([])
    img = QImage(os.path.join(ROOT, "freeglyph", "icon.png")).scaled(256, 256, Qt.KeepAspectRatio,
                                                                      Qt.SmoothTransformation)
    if not img.save(ico, "ICO"):
        print("could not write", ico)
        return 1
    del app
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
           "--name", "FreeGlyph", "--icon", ico,
           "--add-data", os.path.join(ROOT, "freeglyph", "icon.png") + os.pathsep + "freeglyph",
           "--exclude-module", "tkinter", "--exclude-module", "numpy.f2py",
           "--workpath", "build", "--specpath", "build", "--distpath", "dist"]
    for name in UNUSED:
        cmd += ["--exclude-module", "PySide6." + name]
    cmd.append(os.path.join(ROOT, "main.py"))
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())
