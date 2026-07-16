from datetime import datetime
from pathlib import Path
import traceback


PROJECT_ROOT = Path(__file__).resolve().parent
ERROR_LOG_PATH = PROJECT_ROOT / 'data' / 'logs' / 'startup-error.log'


def write_startup_error(error_text):
    ERROR_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with ERROR_LOG_PATH.open('a', encoding='utf-8') as log_file:
        log_file.write(f'\n[{datetime.now():%Y-%m-%d %H:%M:%S}]\n')
        log_file.write(error_text)
        if not error_text.endswith('\n'):
            log_file.write('\n')
    return ERROR_LOG_PATH


def show_startup_error(log_path):
    try:
        import tkinter as tk
        from tkinter import messagebox

        error_root = tk.Tk()
        error_root.withdraw()
        messagebox.showerror(
            '地产成本台账管理系统启动失败',
            f'程序启动时发生错误。\n\n错误日志：\n{log_path}',
            parent=error_root,
        )
        error_root.destroy()
    except Exception:
        # The log remains available even if the graphical error dialog cannot open.
        pass


def main():
    import tkinter as tk
    import ttkbootstrap as ttkb
    from src.views.main_window import MainWindow

    root = tk.Tk()
    root.resizable(True, True)
    # Keep the existing Tk root and startup flow while letting ttkbootstrap
    # provide modern widget elements and semantic dashboard styles.
    ttkb.Style(theme='cosmo')
    app = MainWindow(root)
    app.run()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        log_path = write_startup_error(traceback.format_exc())
        show_startup_error(log_path)
