from datetime import datetime
import traceback

from src.runtime_paths import data_path, initialize_runtime_data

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
            '地产成本综合台账管理系统V1.2.2 启动失败',
            f'程序启动时发生错误。\n\n错误日志：\n{log_path}',
            parent=error_root,
        )
        error_root.destroy()
    except Exception:
        # The log remains available even if the graphical error dialog cannot open.
        pass


def main():
    initialize_runtime_data()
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
