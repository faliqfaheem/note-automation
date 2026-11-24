"""HTML for diagrams and pictures, and the requests the API clients send."""

import base64
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from notes2html.blocks import new_block
from notes2html.images import ImageClient
from notes2html.render import render_document
from notes2html.vision import TextClient
from tests.helpers import tiny_png


class Diagrams(unittest.TestCase):
    """Timelines, flows and mind maps, and pictures without a file."""
    def test_diagrams_render_escaped(self):
        nodes = [{"label": "<b>1957</b>", "detail": "Merdeka", "children": ["a"]},
                 {"label": "1963", "detail": "Malaysia", "children": []}]
        blocks = [new_block("heading", level=1, text="T", page=1)]
        for kind in ("timeline", "flow", "mindmap"):
            d = new_block("diagram", title="Garis masa", page=1)
            d.update(kind=kind, nodes=nodes)
            blocks.append(d)
        html = render_document("T", blocks)
        for kind in ("timeline", "flow", "mindmap"):
            self.assertIn(f'class="diagram diagram-{kind}"', html)
        self.assertIn("&lt;b&gt;1957&lt;/b&gt;", html)

    def test_illustration_without_a_picture_is_not_shown(self):
        block = new_block("illustration", title="Adnan", page=1)
        block.update(kind="illustration")
        self.assertNotIn("<img", render_document("T", [block]))


class Clients(unittest.TestCase):
    """What the text and image clients send, and the picture cache."""
    def test_text_client_sends_no_image(self):
        with mock.patch("notes2html.vision.post_json") as post:
            post.return_value = {"output": [{"type": "message", "content": [
                {"type": "output_text", "text": '{"html": "x"}'}]}], "usage": {}}
            self.assertEqual(TextClient("m", api_key="k").ask("p", {}, "plan"), {"html": "x"})
            content = post.call_args[0][1]["input"][0]["content"]
            self.assertEqual([c["type"] for c in content], ["input_text"])

    def test_images_are_cached(self):
        png = tiny_png()
        reply = {"data": [{"b64_json": base64.b64encode(png).decode()}]}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("notes2html.images.post_json", return_value=reply) as post:
            client = ImageClient("img", cache_dir=tmp, api_key="k")
            self.assertEqual(client.generate("a leaf"), png)
            self.assertEqual(client.generate("a leaf"), png)
            self.assertEqual(post.call_count, 1)
            self.assertIn("Do not draw any text", post.call_args[0][1]["prompt"])
            self.assertEqual(client.usage, {"images": 1, "images_cached": 1})


if __name__ == "__main__":
    unittest.main()
