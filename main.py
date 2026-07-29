from datetime import datetime
import traceback

from src.runtime_paths import data_path, initialize_runtime_data
from src.services.windows_integration import (
    acquire_single_instance,
    release_single_instance,
    set_windows_app_user_model_id,
    start_activation_listener,
)

ERROR_LOG_PATH = data_path('logs', 'startup-error.log', create_parent=True)


def write_startup_error(error_text):
    with open(ERROR_LOG_PATH, 'a', encoding='utf-8') as log_file:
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
            '本地成本台账系统启动失败',
            f'程序启动时发生错误。\n\n错误日志：\n{log_path}',
            parent=error_root,
        )
        error_root.destroy()
    except Exception:
        # The log remains available even if the graphical error dialog cannot open.
        pass


def main():
    if not acquire_single_instance():
        return
    try:
        initialize_runtime_data()
        set_windows_app_user_model_id()
        import tkinter as tk
        import ttkbootstrap as ttkb
        from src.views.main_window import MainWindow

        root = tk.Tk()
        # Keep the native window hidden until the application has finished
        # building its UI, icons, and tray integration.  This avoids showing a
        # small default Tk window before the maximized main window appears.
        root.withdraw()
        root.resizable(True, True)
        # Keep the existing Tk root and startup flow while letting ttkbootstrap
        # provide modern widget elements and semantic dashboard styles.
        ttkb.Style(theme='cosmo')
        app = MainWindow(root)
        start_activation_listener(root, app.maximize_window)
        app.run()
    finally:
        release_single_instance()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        log_path = write_startup_error(traceback.format_exc())
        show_startup_error(log_path)
