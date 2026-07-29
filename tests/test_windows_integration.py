import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from src.services.tray_controller import TrayController
from src.services import windows_integration
from src.views.main_window import MainWindow


class FakeRoot:
    def __init__(self):
        self.calls = []
        self.after_callbacks = []

    def after(self, delay, callback):
        self.after_callbacks.append((delay, callback))

    def withdraw(self):
        self.calls.append("withdraw")

    def deiconify(self):
        self.calls.append("deiconify")

    def state(self, value):
        self.calls.append(("state", value))

    def lift(self):
        self.calls.append("lift")

    def focus_force(self):
        self.calls.append("focus_force")

    def destroy(self):
        self.calls.append("destroy")


class TrayControllerTest(unittest.TestCase):
    def setUp(self):
        self.root = FakeRoot()
        self.controller = TrayController(self.root, "assets/app-icon.png", "本地成本台账系统")

    def test_close_hides_window_without_exiting(self):
        self.controller.hide_window()
        self.assertEqual(self.root.calls, ["withdraw"])

    def test_close_asks_by_default_and_can_remember_minimize(self):
        settings = {'window_close_action': 'ask'}
        save_settings = Mock()
        dialog = Mock()

        def make_dialog(_root, callback):
            dialog.callback = callback
            return dialog

        controller = TrayController(
            self.root, 'assets/app-icon.png', '本地成本台账系统',
            settings_loader=lambda: dict(settings), settings_saver=save_settings,
            close_dialog_factory=make_dialog,
        )
        controller.handle_window_close()
        dialog.callback('minimize', True)
        self.assertEqual(self.root.calls, ['withdraw'])
        save_settings.assert_called_once()
        self.assertEqual(save_settings.call_args.args[0]['window_close_action'], 'minimize')

    def test_saved_close_actions_skip_dialog(self):
        minimize = TrayController(
            self.root, 'assets/app-icon.png', '本地成本台账系统',
            settings_loader=lambda: {'window_close_action': 'minimize'},
            close_dialog_factory=Mock(),
        )
        minimize.handle_window_close()
        self.assertEqual(self.root.calls, ['withdraw'])

        root = FakeRoot()
        exit_controller = TrayController(
            root, 'assets/app-icon.png', '本地成本台账系统',
            settings_loader=lambda: {'window_close_action': 'exit'}, close_dialog_factory=Mock(),
        )
        exit_controller.handle_window_close()
        self.assertEqual(root.calls, ['destroy'])

    def test_tray_show_schedules_window_restore_on_tk_thread(self):
        self.controller._on_show()
        self.assertEqual(len(self.root.after_callbacks), 1)
        self.root.after_callbacks[0][1]()
        self.assertEqual(
            self.root.calls,
            ["deiconify", ("state", "zoomed"), "lift", "focus_force"],
        )

    def test_tray_exit_stops_icon_and_destroys_root_once(self):
        icon = SimpleNamespace(stop=Mock())
        self.controller._icon = icon
        self.controller._on_exit()
        self.assertEqual(len(self.root.after_callbacks), 1)
        self.root.after_callbacks[0][1]()
        self.controller.request_exit()
        icon.stop.assert_called_once()
        self.assertEqual(self.root.calls, ["destroy"])


class MainWindowStartupTest(unittest.TestCase):
    def test_initial_window_is_maximized_before_it_is_shown(self):
        root = FakeRoot()
        window = MainWindow.__new__(MainWindow)
        window.root = root
        window._show_initial_window()
        self.assertEqual(root.calls, [("state", "zoomed"), "deiconify"])


class WindowsIntegrationTest(unittest.TestCase):
    def setUp(self):
        windows_integration._mutex_handle = None
        windows_integration._activation_event_handle = None

    def tearDown(self):
        windows_integration._mutex_handle = None
        windows_integration._activation_event_handle = None

    def test_non_windows_does_not_call_shell_api(self):
        with patch.object(sys, "platform", "linux"):
            self.assertFalse(windows_integration.set_windows_app_user_model_id())

    def test_windows_sets_explicit_app_user_model_id(self):
        shell32 = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=Mock(return_value=0))
        with patch.object(sys, "platform", "win32"), patch.object(
            windows_integration.ctypes, "windll", SimpleNamespace(shell32=shell32)
        ):
            self.assertTrue(windows_integration.set_windows_app_user_model_id())
        shell32.SetCurrentProcessExplicitAppUserModelID.assert_called_once_with(
            windows_integration.APP_USER_MODEL_ID
        )

    def test_second_windows_instance_is_rejected(self):
        kernel32 = SimpleNamespace(
            CreateMutexW=Mock(return_value=123),
            CreateEventW=Mock(return_value=789),
            SetEvent=Mock(),
            CloseHandle=Mock(),
        )
        with patch.object(sys, "platform", "win32"), patch.object(
            windows_integration, "_get_kernel32", return_value=kernel32
        ), patch.object(windows_integration, "_get_last_error", return_value=windows_integration.ERROR_ALREADY_EXISTS):
            self.assertFalse(windows_integration.acquire_single_instance())
        kernel32.SetEvent.assert_called_once_with(789)
        self.assertEqual(kernel32.CloseHandle.call_args_list, [((789,),), ((123,),)])

    def test_second_instance_uses_mutex_error_not_event_error(self):
        kernel32 = SimpleNamespace(
            CreateMutexW=Mock(return_value=123),
            CreateEventW=Mock(return_value=789),
            SetEvent=Mock(),
            CloseHandle=Mock(),
        )
        errors = [windows_integration.ERROR_ALREADY_EXISTS, 0]
        with patch.object(sys, "platform", "win32"), patch.object(
            windows_integration, "_get_kernel32", return_value=kernel32
        ), patch.object(windows_integration, "_get_last_error", side_effect=errors):
            self.assertFalse(windows_integration.acquire_single_instance())
        kernel32.SetEvent.assert_called_once_with(789)

    def test_first_windows_instance_holds_then_releases_mutex(self):
        kernel32 = SimpleNamespace(
            CreateMutexW=Mock(return_value=456),
            CreateEventW=Mock(return_value=654),
            CloseHandle=Mock(),
        )
        with patch.object(sys, "platform", "win32"), patch.object(
            windows_integration, "_get_kernel32", return_value=kernel32
        ), patch.object(windows_integration, "_get_last_error", return_value=0):
            self.assertTrue(windows_integration.acquire_single_instance())
            self.assertTrue(windows_integration.acquire_single_instance())
            windows_integration.release_single_instance()
        kernel32.CreateMutexW.assert_called_once_with(
            None, False, windows_integration.SINGLE_INSTANCE_MUTEX
        )
        self.assertEqual(kernel32.CloseHandle.call_args_list, [((654,),), ((456,),)])

    def test_activation_listener_maximizes_existing_window(self):
        root = FakeRoot()
        activate_window = Mock()
        kernel32 = SimpleNamespace(WaitForSingleObject=Mock(return_value=windows_integration.WAIT_OBJECT_0))
        windows_integration._activation_event_handle = 987
        with patch.object(sys, "platform", "win32"), patch.object(
            windows_integration, "_get_kernel32", return_value=kernel32
        ):
            windows_integration.start_activation_listener(root, activate_window)
            self.assertEqual(len(root.after_callbacks), 1)
            root.after_callbacks[0][1]()
        activate_window.assert_called_once()


class IconAssetTest(unittest.TestCase):
    def test_icon_contains_all_required_sizes_without_white_corners(self):
        icon_path = Path(__file__).resolve().parents[1] / "assets" / "app.ico"
        expected_sizes = {(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)}
        with Image.open(icon_path) as icon:
            self.assertEqual(set(icon.ico.sizes()), expected_sizes)
            for size in expected_sizes:
                red, green, blue, alpha = icon.ico.getimage(size).convert("RGBA").getpixel((0, 0))
                self.assertEqual(alpha, 255)
                self.assertLess(max(red, green, blue), 220)


if __name__ == "__main__":
    unittest.main()
