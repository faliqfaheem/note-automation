"""The whole pipeline with faked models: outputs, review lines, cache."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from notes2html import pipeline
from notes2html.images import ImageClient
from notes2html.vision import TextClient, VisionClient, VisionError
from tests.helpers import echo_text_ask, notes_pdf, tiny_png


def model_answer(job_page_no):
    """The fake page reader's answer for one page."""
    return {"unreadable": False, "blocks": [
        {"type": "heading", "level": 1, "text": f"Chapter {job_page_no} Photosynthesis"},
        {"type": "paragraph", "text": f"Page {job_page_no}: plants convert light energy into "
                                      "chemical energy stored in glucose. This process takes "
                                      "place in the chloroplast and "
                                      "releases oxygen as a by-product of the reaction."},
        {"type": "list", "items": ["Light dependent reaction", "Light independent reaction"],
         "ordered": False},
        {"type": "figure", "figure_ids": [1], "caption": "A leaf"},
        {"type": "paragraph", "text": f"The leaf is the main site of photosynthesis, page {job_page_no}."},
    ]}


def fake_ask(self, prompt, schema, image, name, force=False):
    """The fake page reader: model_answer for the page in the cache name ("p002")."""
    return model_answer(int(name[1:]))


def content_review(result):
    """The review lines without the design lines every run now adds."""
    return [r for r in result.review if not r.startswith("design")]


def run(pdf, out, vision=None, **kw):
    """pipeline.convert with the page reader faked (`vision`), the echo planner/writer and
    an image model that returns a tiny PNG."""
    with mock.patch.object(VisionClient, "ask", vision or fake_ask), \
            mock.patch.object(TextClient, "ask", echo_text_ask), \
            mock.patch.object(ImageClient, "generate", return_value=tiny_png()), \
            mock.patch.object(ImageClient, "redraw", return_value=tiny_png()) as redraw:
        run.redraw = redraw
        return pipeline.convert(pdf, out, log=lambda *_: None, **kw)


class WithModel(unittest.TestCase):
    """Whole runs with the faked models."""
    def test_textbook_figures_are_redrawn_never_copied(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run(notes_pdf(Path(tmp) / "Bio Notes.pdf"), Path(tmp) / "out")
            html = result.html_path.read_text(encoding="utf-8")
            self.assertEqual(result.out_dir.name, "bio-notes")
            self.assertEqual(result.figures, 2)                        # both cropped ...
            self.assertEqual(run.redraw.call_count, 2)                 # ... and sent as references
            reference = run.redraw.call_args[0][1]
            self.assertTrue(reference.startswith(b"\x89PNG"))
            images = sorted(p.name for p in (result.out_dir / "images").iterdir())
            self.assertEqual(images, ["ai_illustration1.png", "ai_illustration2.png"])   # no crops
            self.assertNotIn("p001_fig1", html)
            self.assertIn('alt="A leaf"', html)
            self.assertEqual(content_review(result), [])

    def test_dropped_text_is_flagged(self):
        def lazy(self, prompt, schema, image, name, force=False):
            """A page reader that leaves out nearly everything."""
            return {"unreadable": False, "blocks": [{"type": "heading", "level": 1, "text": "Hi"}]}
        with tempfile.TemporaryDirectory() as tmp:
            result = run(notes_pdf(Path(tmp) / "n.pdf", pages=1), Path(tmp) / "out", lazy)
            self.assertIn("text layer's words", result.review[0])

    def test_running_footer_is_dropped_and_not_counted(self):
        # the kata kerja shape: a two-line footer on every page, kept by the model on page 1 only
        footer = ["WADAH KETERAMPILAN BAHASA MELAYU PT3 & SPM 2020",
                  "E-mail : someone@example.com   Blog : www.example.blogspot.com"]

        def keeps_footer_once(self, prompt, schema, image, name, force=False):
            """A page reader that keeps the running footer on page 1 only."""
            answer = model_answer(int(name[1:]))
            if name == "p001":
                answer["blocks"].append({"type": "paragraph", "text": "\n".join(footer)})
            return answer
        with tempfile.TemporaryDirectory() as tmp:
            pdf = notes_pdf(Path(tmp) / "n.pdf", footer=footer)
            result = run(pdf, Path(tmp) / "out", keeps_footer_once)
            html = result.html_path.read_text(encoding="utf-8")
            self.assertNotIn("WADAH", html)
            self.assertEqual(len(content_review(result)), 1)
            self.assertIn("running header/footer", content_review(result)[0])
            self.assertIn("page 1", content_review(result)[0])

    def test_failed_page_falls_back_to_the_text_layer(self):
        calls = []

        def flaky(self, prompt, schema, image, name, force=False):
            """A page reader that fails on page 2."""
            calls.append(name)
            if name == "p002":
                raise VisionError("HTTP 400: bad")
            return model_answer(1)
        with tempfile.TemporaryDirectory() as tmp:
            result = run(notes_pdf(Path(tmp) / "n.pdf"), Path(tmp) / "out", flaky, workers=1)
            self.assertTrue(any("page 2: model call failed" in r for r in result.review))
            self.assertIn("Chapter 2 Photosynthesis", result.html_path.read_text(encoding="utf-8"))

    def test_every_page_failing_stops_the_run(self):
        def broken(self, *a, **k):
            """A page reader that always fails."""
            raise VisionError("no key")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(VisionClient, "ask", broken), \
                    self.assertRaisesRegex(RuntimeError, "every page"):
            pipeline.convert(notes_pdf(Path(tmp) / "n.pdf"), Path(tmp) / "out",
                             log=lambda *_: None)


class Cache(unittest.TestCase):
    """Cached answers are reused."""
    def test_second_call_is_served_from_the_cache(self):
        answer = {"blocks": [], "unreadable": False}
        response = mock.Mock(status_code=200, headers={})
        response.json.return_value = {
            "status": "completed",
            "output": [{"type": "message",
                        "content": [{"type": "output_text", "text": json.dumps(answer)}]}],
            "usage": {"input_tokens": 10, "output_tokens": 5}}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("notes2html.vision.requests.post", return_value=response) as post:
            client = VisionClient("m", cache_dir=tmp, api_key="sk-test")
            self.assertEqual(client.ask("p", {}, b"img", "p001"), answer)
            self.assertEqual(client.ask("p", {}, b"img", "p001"), answer)
            self.assertEqual(post.call_count, 1)
            client.ask("changed prompt", {}, b"img", "p001")
            self.assertEqual(post.call_count, 2)
            self.assertEqual(client.usage["cached"], 1)

    def test_no_key_is_a_clear_error(self):
        with mock.patch.dict("os.environ", {}, clear=True), \
                self.assertRaisesRegex(VisionError, "OPENAI_API_KEY"):
            VisionClient("m").ask("p", {}, b"img", "p001")


if __name__ == "__main__":
    unittest.main()
