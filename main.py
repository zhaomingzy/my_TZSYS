import sys
import traceback

try:
    import tkinter as tk
    from tkinter import ttk
    from src.views.main_window import MainWindow

    root = tk.Tk()
    root.resizable(True, True)
    style = ttk.Style()
    style.theme_use('clam')
    app = MainWindow(root)
    app.run()
except Exception as e:
    traceback.print_exc()
    input('Press Enter to exit...')
