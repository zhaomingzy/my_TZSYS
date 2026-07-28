"""System tray lifecycle for the Tkinter desktop application."""

from __future__ import annotations

from pathlib import Path


class TrayController:
    """Keep the app reachable while its main window is hidden."""

    def __init__(self, root, icon_path: str, app_name: str) -> None:
        self.root = root
        self.icon_path = Path(icon_path)
        self.app_name = app_name
        self._icon = None
        self._exiting = False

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
