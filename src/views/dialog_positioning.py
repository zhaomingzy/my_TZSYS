"""Shared first-paint positioning for application dialogs."""

from __future__ import annotations

import tkinter as tk


def create_centered_toplevel(parent) -> tk.Toplevel:
    """Create a dialog that becomes visible only after its final size is centered."""
    window = tk.Toplevel(parent)
    window.withdraw()
    # Some ttk constructors and the Windows window manager process idle work
    # while widgets are still being added.  Keep the dialog unmapped until its
    # geometry has settled, then position and reveal it in one paint.
    after_id = window.after(100, lambda target=window: show_centered(target))
    window.bind(
        '<Destroy>',
        lambda event, target=window, callback_id=after_id: _cancel_pending_center(event, target, callback_id),
        add='+',
    )
    return window


def show_centered(window: tk.Toplevel) -> None:
    """Place a dialog in the screen center and reveal it after layout settles."""
    if not window.winfo_exists():
        return
    try:
        window.update_idletasks()
        width = max(window.winfo_width(), window.winfo_reqwidth(), 1)
        height = max(window.winfo_height(), window.winfo_reqheight(), 1)
        x, y = center_coordinates(
            window.winfo_screenwidth(), window.winfo_screenheight(), width, height,
        )
        window.geometry(f'+{x}+{y}')
        window.deiconify()
    except tk.TclError:
        pass


def _cancel_pending_center(event, window: tk.Toplevel, after_id: str) -> None:
    """Avoid invoking the delayed first-paint callback after a dialog closes."""
    if event.widget is not window:
        return
    try:
        window.after_cancel(after_id)
    except tk.TclError:
        pass


def center_coordinates(screen_width: int, screen_height: int, width: int, height: int) -> tuple[int, int]:
    """Return an on-screen top-left position for a centered dialog."""
    return (
        max((int(screen_width) - int(width)) // 2, 0),
        max((int(screen_height) - int(height)) // 2, 0),
    )
