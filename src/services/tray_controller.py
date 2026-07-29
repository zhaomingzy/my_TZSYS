"""System tray lifecycle for the Tkinter desktop application."""

from __future__ import annotations

from pathlib import Path

from src.services.app_settings import load_app_settings, save_app_settings
from src.views.dialog_positioning import create_centered_toplevel


class CloseActionDialog:
    """Modal close decision that keeps the main window in the user's control."""

    def __init__(self, parent, on_choice) -> None:
        import tkinter as tk
        from tkinter import ttk

        self._on_choice = on_choice
        self.window = create_centered_toplevel(parent)
        self.window.title('关闭本地成本台账系统')
        self.window.resizable(False, False)
        self.window.transient(parent)
        self.window.protocol('WM_DELETE_WINDOW', self.dismiss)

        body = ttk.Frame(self.window, padding=18)
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text='要如何处理当前窗口？').pack(anchor='w', pady=(0, 10))
        self.action_var = tk.StringVar(value='minimize')
        ttk.Radiobutton(
            body, text='最小化到系统托盘', value='minimize', variable=self.action_var,
        ).pack(anchor='w', pady=2)
        ttk.Radiobutton(
            body, text='退出程序', value='exit', variable=self.action_var,
        ).pack(anchor='w', pady=2)
        self.remember_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            body, text='记住此选择，后续不再提示', variable=self.remember_var,
        ).pack(anchor='w', pady=(10, 0))
        actions = ttk.Frame(body)
        actions.pack(fill=tk.X, pady=(16, 0))
        ttk.Button(actions, text='取消', command=self.dismiss).pack(side=tk.RIGHT)
        confirm = ttk.Button(actions, text='确定', command=self.confirm, style='Primary.TButton')
        confirm.pack(side=tk.RIGHT, padx=(0, 8))
        confirm.focus_set()
        self.window.bind('<Return>', lambda _event: self.confirm())
        self.window.bind('<Escape>', lambda _event: self.dismiss())
        self.window.grab_set()

    def confirm(self) -> None:
        action = self.action_var.get()
        remember = self.remember_var.get()
        self.dismiss()
        self._on_choice(action, remember)

    def dismiss(self) -> None:
        try:
            self.window.grab_release()
        except Exception:
            pass
        if self.window.winfo_exists():
            self.window.destroy()


class TrayController:
    """Keep the app reachable while its main window is hidden."""

    def __init__(
        self,
        root,
        icon_path: str,
        app_name: str,
        settings_loader=load_app_settings,
        settings_saver=save_app_settings,
        close_dialog_factory=CloseActionDialog,
    ) -> None:
        self.root = root
        self.icon_path = Path(icon_path)
        self.app_name = app_name
        self._icon = None
        self._exiting = False
        self._settings_loader = settings_loader
        self._settings_saver = settings_saver
        self._close_dialog_factory = close_dialog_factory

    def start(self) -> bool:
        if self._icon is not None:
            return True

        try:
            from PIL import Image
            import pystray
        except ImportError:
            # Source environments may not have the optional tray dependency
            # installed yet.  The desktop application must remain usable.
            return False

        try:
            image = Image.open(self.icon_path).convert("RGBA")
        except OSError:
            return False
        menu = pystray.Menu(
            # Windows invokes the default menu item when the tray icon is double-clicked.
            pystray.MenuItem("显示主窗口", self._on_show, default=True),
            pystray.MenuItem("退出程序", self._on_exit),
        )
        self._icon = pystray.Icon("local-cost-ledger", image, self.app_name, menu)
        self._icon.run_detached()
        return True

    def hide_window(self) -> None:
        if not self._exiting:
            self.root.withdraw()

    def handle_window_close(self) -> None:
        """Honor the saved close preference, or ask with minimize preselected."""
        action = self._settings_loader().get('window_close_action', 'ask')
        if action == 'minimize':
            self.hide_window()
        elif action == 'exit':
            self.request_exit()
        else:
            self._close_dialog_factory(self.root, self._apply_close_choice)

    def _apply_close_choice(self, action: str, remember: bool) -> None:
        if remember:
            settings = self._settings_loader()
            settings['window_close_action'] = action
            self._settings_saver(settings)
        if action == 'exit':
            self.request_exit()
        else:
            self.hide_window()

    def show_window(self) -> None:
        self.maximize_window()

    def maximize_window(self) -> None:
        self.root.deiconify()
        self.root.state("zoomed")
        self.root.lift()
        self.root.focus_force()

    def request_exit(self) -> None:
        if self._exiting:
            return
        self._exiting = True
        self.stop()
        self.root.destroy()

    def stop(self) -> None:
        if self._icon is not None:
            self._icon.stop()
            self._icon = None

    def _on_show(self, _icon=None, _item=None) -> None:
        self.root.after(0, self.show_window)

    def _on_exit(self, _icon=None, _item=None) -> None:
        self.root.after(0, self.request_exit)
