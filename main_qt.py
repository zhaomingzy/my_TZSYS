"""Parallel PySide6 prototype entry point; legacy Tkinter remains in main.py."""

import sys

from src.qt_app.window import MainWindow, create_application


if __name__ == '__main__':
    app = create_application(sys.argv)
    window = MainWindow()
    window.show()
    raise SystemExit(app.exec())
