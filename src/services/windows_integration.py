"""Windows shell integration used by the desktop application."""

from __future__ import annotations

import ctypes
import sys


APP_USER_MODEL_ID = "localcostledger.desktop"
SINGLE_INSTANCE_MUTEX = r"Local\localcostledger.desktop"
SINGLE_INSTANCE_ACTIVATION_EVENT = r"Local\localcostledger.desktop.activate"
ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0

_mutex_handle = None
_activation_event_handle = None


def _get_kernel32():
    return ctypes.WinDLL("kernel32", use_last_error=True)


def _get_last_error() -> int:
    return ctypes.get_last_error()


def set_windows_app_user_model_id(user_model_id: str = APP_USER_MODEL_ID) -> bool:
    """Associate the process with a stable Windows taskbar identity."""
    if sys.platform != "win32":
        return False
    try:
        result = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(user_model_id)
    except (AttributeError, OSError):
        return False
    return result >= 0


def acquire_single_instance() -> bool:
    """Return False when another instance already owns the Windows mutex."""
    global _mutex_handle, _activation_event_handle
    if _mutex_handle is not None or sys.platform != "win32":
        return True
    try:
        kernel32 = _get_kernel32()
        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX)
        mutex_last_error = _get_last_error()
    except (AttributeError, OSError):
        return True
    if not handle:
        return True
    activation_event = kernel32.CreateEventW(None, False, False, SINGLE_INSTANCE_ACTIVATION_EVENT)
    if mutex_last_error == ERROR_ALREADY_EXISTS:
        if activation_event:
            kernel32.SetEvent(activation_event)
            kernel32.CloseHandle(activation_event)
        kernel32.CloseHandle(handle)
        return False
    _mutex_handle = handle
    _activation_event_handle = activation_event
    return True


def start_activation_listener(root, activate_window, interval_ms: int = 200) -> None:
    """Restore the first instance when a later launch signals its event."""
    if _activation_event_handle is None or sys.platform != "win32":
        return

    def poll() -> None:
        if _activation_event_handle is None:
            return
        try:
            activated = _get_kernel32().WaitForSingleObject(_activation_event_handle, 0) == WAIT_OBJECT_0
        except (AttributeError, OSError):
            activated = False
        if activated:
            activate_window()
        if _activation_event_handle is not None:
            root.after(interval_ms, poll)

    root.after(interval_ms, poll)


def release_single_instance() -> None:
    """Release the process mutex once the application exits."""
    global _mutex_handle, _activation_event_handle
    if (_mutex_handle is None and _activation_event_handle is None) or sys.platform != "win32":
        return
    try:
        kernel32 = _get_kernel32()
        if _activation_event_handle is not None:
            kernel32.CloseHandle(_activation_event_handle)
        if _mutex_handle is not None:
            kernel32.CloseHandle(_mutex_handle)
    except (AttributeError, OSError):
        pass
    finally:
        _mutex_handle = None
        _activation_event_handle = None
