"""Les sites s'ouvrent dans la fenêtre du navigateur par défaut."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import actions  # noqa: E402

CHROME = {"id": 7, "app": "google-chrome.desktop", "wm": "google-chrome", "title": "GitHub - Google Chrome"}
APPLI = {"id": 9, "app": "google-chrome.desktop", "wm": "chrome-github.com__-Default", "title": "GitHub"}


class Navigateur(unittest.TestCase):
    def ouvrir(self, fenetres, *args):
        default = mock.Mock(get_id=lambda: "google-chrome.desktop")
        with mock.patch.object(actions.collect, "windows", lambda: {"windows": fenetres}), \
                mock.patch.object(actions.Gio.AppInfo, "get_default_for_uri_scheme", lambda _: default), \
                mock.patch.object(actions, "window") as devant, \
                mock.patch.object(actions, "DRY", lambda: False), \
                mock.patch.object(actions, "spawn", return_value=(True, "")) as lance:
            actions.web(*args)
        return devant, lance

    def test_onglet_dans_la_fenetre_ouverte(self):
        devant, lance = self.ouvrir([CHROME], "https://example.org/", "x")
        devant.assert_called_once_with("7")
        lance.assert_called_once_with(["xdg-open", "https://example.org/"], "x", maximize=False)

    def test_sans_navigateur_ouvert_la_fenetre_est_agrandie(self):
        devant, lance = self.ouvrir([APPLI], "https://example.org/", "x")
        devant.assert_not_called()
        lance.assert_called_once_with(["xdg-open", "https://example.org/"], "x", maximize=True)

    def test_page_deja_a_l_ecran(self):
        devant, lance = self.ouvrir([CHROME], "https://github.com/", "x", ("GitHub",))
        devant.assert_called_once_with("7")
        lance.assert_not_called()


if __name__ == "__main__":
    unittest.main()
