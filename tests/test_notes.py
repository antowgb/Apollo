"""Note capture: nothing is lost, and the model only chooses among existing folders."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import notes  # noqa: E402


def chooses(folder, title="Roman concrete lasts", body="Roman concrete hardens in seawater."):
    return lambda text, folders, language: {"folder": folder, "title": title, "text": body}


class Notes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = {**notes.DEFAULTS, "dir": Path(tmp.name)}

    def note(self, chooser, text="Le béton romain durcit avec l'eau de mer."):
        path = notes.capture(text, self.cfg)
        return notes.sort(path, text, self.cfg, chooser)

    def inbox(self):
        return list((self.cfg["dir"] / "Inbox").iterdir())

    def test_translated_renamed_and_filed(self):
        path, folder = self.note(chooses("History"))
        self.assertEqual(path, self.cfg["dir"] / "Knowledge/History/Roman concrete lasts.md")
        self.assertEqual(folder, "History")
        self.assertIn("Roman concrete hardens in seawater.", path.read_text())
        self.assertNotIn("béton", path.read_text())
        self.assertEqual(self.inbox(), [])

    def test_without_a_folder_it_stays_in_the_inbox_but_translated(self):
        for chooser in (chooses("?"), chooses("../elsewhere")):
            path, folder = self.note(chooser)
            self.assertIsNone(folder)
            self.assertEqual(path.parent, self.cfg["dir"] / "Inbox")
            self.assertIn("Roman concrete", path.read_text())
        self.assertEqual(len(self.inbox()), 2)

    def test_if_the_model_fails_the_original_text_stays(self):
        for chooser in (lambda *_: {}, chooses("History", body=""), self.unreachable):
            path, folder = self.note(chooser)
            self.assertIsNone(folder)
            self.assertIn("béton romain", path.read_text())

    def test_a_note_that_is_too_long_is_not_cut(self):
        text = "word " * 2000
        path, folder = self.note(chooses("History"), text)
        self.assertIsNone(folder)
        self.assertIn(text.strip(), path.read_text())

    def test_without_a_language_the_text_stays_as_is(self):
        self.cfg["language"] = ""
        path, _ = self.note(chooses("History"))
        self.assertIn("Le béton romain", path.read_text())

    def unreachable(self, *_):
        raise OSError("connection refused")

    def test_existing_folders_are_the_categories(self):
        (self.cfg["dir"] / "Knowledge/Cooking/Bread").mkdir(parents=True)
        (self.cfg["dir"] / "Knowledge/.trash").mkdir()
        self.assertEqual(notes.categories(self.cfg), ["Cooking", "Cooking/Bread"])

    def test_nothing_is_overwritten_and_the_title_stays_in_the_folder(self):
        first, _ = self.note(chooses("History", "../../Rome: the [concrete]?"))
        second, _ = self.note(chooses("History", "../../Rome: the [concrete]?"))
        self.assertEqual(first.parent, self.cfg["dir"] / "Knowledge/History")
        self.assertEqual(first.name, "Rome the concrete.md")
        self.assertEqual(second.name, "Rome the concrete 2.md")


if __name__ == "__main__":
    unittest.main()
