import unittest

from src.views.dialog_positioning import center_coordinates


class DialogPositioningTests(unittest.TestCase):
    def test_centers_a_standard_dialog(self):
        self.assertEqual(center_coordinates(1920, 1080, 1180, 600), (370, 240))

    def test_keeps_oversized_dialog_on_screen(self):
        self.assertEqual(center_coordinates(1000, 700, 1280, 760), (0, 0))


if __name__ == '__main__':
    unittest.main()
