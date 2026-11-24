"""The command line: subject folders and the worked-examples question."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pdf_to_html as cli


class SubjectFolders(unittest.TestCase):
    """The subject comes from the PDF's folder under input/."""
    def setUp(self):
        """A temporary input/ folder."""
        self.tmp = tempfile.TemporaryDirectory()
        self.input = Path(self.tmp.name) / "input"
        for sub in ("sejarah", "matematik", "geografi"):
            (self.input / sub).mkdir(parents=True)
        for rel in ("loose.pdf", "sejarah/a.pdf", "sejarah/b.PDF", "matematik/a.pdf",
                    "sejarah/notes.txt"):
            (self.input / rel).write_bytes(b"")
        patch = mock.patch.object(cli, "INPUT", self.input)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_subject_comes_from_the_folder(self):
        self.assertEqual(cli.subject_of(self.input / "sejarah" / "a.pdf"), "sejarah")
        self.assertIsNone(cli.subject_of(self.input / "loose.pdf"))

    def test_unknown_subject_folder_is_reported_not_guessed(self):
        with self.assertRaises(ValueError) as e:
            cli.subject_of(self.input / "geografi" / "x.pdf")
        self.assertIn("sejarah", str(e.exception))

    def test_all_inputs_reads_every_subject_folder(self):
        names = [p.relative_to(self.input).as_posix() for p in cli.all_inputs()]
        self.assertEqual(names, ["loose.pdf", "matematik/a.pdf", "sejarah/a.pdf", "sejarah/b.PDF"])

    def test_resolve_a_subject_name_or_a_bare_file_name(self):
        self.assertEqual(len(cli.resolve("sejarah")), 2)
        self.assertEqual(cli.resolve("b.PDF"), [self.input / "sejarah" / "b.PDF"])
        with self.assertRaises(SystemExit):           # a.pdf is in two subject folders
            cli.resolve("a.pdf")
        with self.assertRaises(SystemExit):
            cli.resolve("missing.pdf")


if __name__ == "__main__":
    unittest.main()


class AskMaxExamples(unittest.TestCase):
    """The worked-examples question at the start of a run."""
    def ask(self, *answers):
        """ask_max_examples, answered with `answers` in turn."""
        replies = iter(answers)
        with mock.patch("builtins.print"):
            return cli.ask_max_examples(read=lambda _: next(replies), interactive=True)

    def test_enter_means_three_and_a_number_is_kept(self):
        self.assertEqual(self.ask(""), 3)
        self.assertEqual(self.ask("8"), 8)
        self.assertEqual(self.ask("0"), 0)

    def test_bad_answers_are_asked_again(self):
        self.assertEqual(self.ask("lots", "99", "-1", "5"), 5)

    def test_no_terminal_means_three(self):
        self.assertEqual(cli.ask_max_examples(read=None, interactive=False), 3)
