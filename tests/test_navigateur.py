"""Websites open in the default browser's window."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import actions  # noqa: E402

CHROME = {"id": 7, "app": "google-chrome.desktop", "wm": "google-chrome", "title": "GitHub - Google Chrome"}
APPWINDOW = {"id": 9, "app": "google-chrome.desktop", "wm": "chrome-github.com__-Default", "title": "GitHub"}


class Browser(unittest.TestCase):
    def open(self, windows, *args):
        default = mock.Mock(get_id=lambda: "google-chrome.desktop")
        with mock.patch.object(actions.collect, "windows", lambda: {"windows": windows}), \
                mock.patch.object(actions.Gio.AppInfo, "get_default_for_uri_scheme", lambda _: default), \
                mock.patch.object(actions, "window") as front, \
                mock.patch.object(actions, "DRY", lambda: False), \
                mock.patch.object(actions, "spawn", return_value=(True, "")) as launch:
            actions.web(*args)
        return front, launch

    def test_tab_in_the_open_window(self):
        front, launch = self.open([CHROME], "https://example.org/", "x")
        front.assert_called_once_with("7")
        launch.assert_called_once_with(["xdg-open", "https://example.org/"], "x", maximize=False)

    def test_without_an_open_browser_the_window_is_maximized(self):
        front, launch = self.open([APPWINDOW], "https://example.org/", "x")
        front.assert_not_called()
        launch.assert_called_once_with(["xdg-open", "https://example.org/"], "x", maximize=True)

    def test_page_already_on_screen(self):
        front, launch = self.open([CHROME], "https://github.com/", "x", ("GitHub",))
        front.assert_called_once_with("7")
        launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
