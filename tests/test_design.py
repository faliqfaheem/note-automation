"""The AI design: colours, menus, section layouts, and whole runs with the design."""

import tempfile
import unittest
from pathlib import Path

from notes2html import design
from notes2html.blocks import new_block
from notes2html.render import arrange, render_document
from tests.helpers import notes_pdf, sample_design
from tests.test_pipeline import run


class Colours(unittest.TestCase):
    """WCAG contrast arithmetic and fixing unreadable colours."""
    def test_contrast_ratio(self):
        self.assertAlmostEqual(design.contrast("#000000", "#ffffff"), 21, places=1)
        self.assertAlmostEqual(design.contrast("#ffffff", "#ffffff"), 1, places=3)

    def test_unreadable_colours_are_made_readable(self):
        d, review = design.check_design(sample_design(colours={
            **sample_design()["colours"], "text": "#eeeeee", "c2": "#ffee88",
            "header_text": "#3b2a1a"}), 1)
        c = d.colours
        self.assertGreaterEqual(design.contrast(c["text"], c["bg"]), 4.5)
        self.assertGreaterEqual(design.contrast(c["c2"], c["card"]), 4.5)
        self.assertGreaterEqual(design.contrast(c["header_text"], c["header_bg"]), 4.5)
        self.assertIn("made readable", review[-1])

    def test_a_dark_page_gets_light_text(self):
        dark = {**sample_design()["colours"], "bg": "#14161a", "card": "#1d2026", "text": "#333333"}
        d, _ = design.check_design(sample_design(colours=dark), 1)
        self.assertGreater(design.luminance(d.colours["text"]), design.luminance("#333333"))
        self.assertGreaterEqual(design.contrast(d.colours["text"], d.colours["card"]), 4.5)


class Menus(unittest.TestCase):
    """Only menu values are kept."""
    def test_a_good_answer_is_kept(self):
        d, review = design.check_design(sample_design(), 3)
        self.assertEqual((d.header, d.sections, d.fonts), ("illustrated", "timeline", "classic"))
        self.assertEqual(d.layouts, {1: "profiles"})
        self.assertEqual(review, [])

    def test_off_menu_values_fall_back_one_by_one(self):
        d, review = design.check_design(sample_design(
            sections="hologram", fonts="Comic Sans", colours={**sample_design()["colours"], "bg": "red"},
            section_layouts=[{"section": 9, "layout": "profiles"}, {"section": 1, "layout": "3d"}]), 2)
        self.assertEqual((d.header, d.fonts, d.sections), ("illustrated", "classic", "cards"))
        self.assertEqual(d.colours["bg"], design.SAFE["bg"])
        self.assertEqual(d.layouts, {})
        self.assertEqual(len(review), 3)

    def test_css_has_each_choice(self):
        d, _ = design.check_design(sample_design(), 1)
        css = d.css()
        for bit in ("--bg:#fbf7ef", ".ss-timeline", ".bx-rounded-soft", ".dn-airy",
                    "'Merriweather'"):
            self.assertIn(bit, css)
        self.assertIn("fonts.googleapis.com", d.fonts_url)


def section(*blocks):
    """A section: a level-2 heading, then `blocks`."""
    return [new_block("heading", level=2, text="Bahagian", page=1), *blocks]


class Layouts(unittest.TestCase):
    """render.arrange: each section's layout."""
    def pieces(self, *blocks):
        """(block, html) pairs as render builds them; the html shows the text or type."""
        return [(b, f"<x>{b.get('text') or b['type']}</x>") for b in blocks]

    def test_profiles_put_each_subheading_in_a_card(self):
        p = self.pieces(new_block("paragraph", text="intro"),
                        new_block("heading", level=3, text="Tunku"), new_block("paragraph", text="a"),
                        new_block("heading", level=3, text="Jugah"), new_block("paragraph", text="b"))
        out = arrange(p, "profiles")
        self.assertTrue(out.startswith("<x>intro</x>"))
        self.assertEqual(out.count('<div class="grp">'), 2)
        self.assertEqual(arrange(p[:3], "profiles"), "\n".join(h for _, h in p[:3]))   # one group: as is

    def test_cards_only_for_short_text_and_boxes_stay_outside(self):
        def H(t):
            return new_block("heading", level=3, text=t)

        def P(t):
            return new_block("paragraph", text=t)

        tip = new_block("callout", callout_kind="tip", text="Tip SPM")
        p = self.pieces(P("intro"), H("Tunku"), P("bapa kemerdekaan"), H("Jugah"), P("tokoh Sarawak"),
                        tip, new_block("diagram", title="Peta"))
        out = arrange(p, "comparison")
        cards, after = out.split('<div class="grps">')[1].split("</div></div>", 1)
        self.assertEqual(cards.count('<div class="grp">'), 2)
        self.assertNotIn("Tip SPM", cards)                 # the tip and the diagram come after the cards
        self.assertIn("<x>Tip SPM</x>", after)
        self.assertIn("<x>diagram</x>", after)
        # a group with a table, or a long one, keeps the whole section full width
        with_table = self.pieces(H("A"), P("a"), H("B"), new_block("table", rows=[["x"]]))
        self.assertNotIn("grps", arrange(with_table, "comparison"))
        long_one = self.pieces(H("A"), P("kata " * 120), H("B"), P("b"))
        self.assertNotIn("grps", arrange(long_one, "profiles"))

    def test_focus_and_table_first(self):
        p = self.pieces(new_block("paragraph", text="intro"), new_block("list", items=["x"]),
                        new_block("callout", callout_kind="definition", text="def"),
                        new_block("table", rows=[["a"]]))
        self.assertIn('<div class="focus-box"><x>def</x></div>', arrange(p, "focus"))
        moved = arrange(p, "table-first").split("\n")
        self.assertEqual(moved[:2], ["<x>intro</x>", "<x>table</x>"])
        self.assertEqual(len(moved), 4)                                         # nothing dropped

    def test_page_uses_the_design(self):
        d, _ = design.check_design(sample_design(), 2)
        pic = new_block("illustration", title="Daun", page=1)
        pic.update(kind="illustration", src="images/ai_illustration1.png")
        blocks = [new_block("heading", level=1, text="Nota", page=1),
                  new_block("heading", level=2, text="Satu", page=1),
                  new_block("paragraph", text="x", page=1),
                  new_block("heading", level=2, text="Dua", page=1), pic]
        html = render_document("Nota", blocks, "sejarah", design=d)
        self.assertIn("ss-timeline", html)
        self.assertIn("lay-profiles", html)
        self.assertNotIn("hero-list", html)                                   # no section list in the header
        self.assertNotIn("<li>Satu</li>", html)
        self.assertNotIn('<nav', html)                                          # never a contents bar
        self.assertNotIn("study-note", html)
        self.assertIn("Merriweather", html)
        d2, _ = design.check_design(sample_design(), 2)
        self.assertIn("background-image:url('images/ai_illustration1.png')",
                      render_document("Nota", blocks, "sejarah", design=d2))

    def test_without_a_design_the_safe_default_is_used(self):
        blocks = section(new_block("paragraph", text="x", page=1))
        html = render_document("Nota", blocks, "sejarah")
        self.assertIn("subject-sejarah design-ai hd-illustrated ss-cards", html)
        self.assertIn(design.SAFE["bg"], html)


class FullRun(unittest.TestCase):
    """Whole runs always use the AI design."""
    def test_every_run_has_the_ai_design_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run(notes_pdf(Path(tmp) / "n.pdf"), Path(tmp) / "out")
            html = result.html_path.read_text(encoding="utf-8")
            self.assertEqual(result.html_path.name, "index.html")
            self.assertIn("design-ai hd-illustrated ss-timeline", html)
            self.assertNotIn("<nav", html)
            self.assertFalse((result.out_dir / "index-ai.html").exists())
            self.assertFalse((result.out_dir / "compare.html").exists())
            self.assertTrue(result.review[0].startswith("design (AI): illustrated header"))

    def test_a_note_without_pictures_gets_a_cover_for_its_header(self):
        from tests.test_pipeline import model_answer

        def no_figures(self, prompt, schema, image, name, force=False):
            """The fake page reader, with no figures."""
            answer = model_answer(int(name[1:]))
            answer["blocks"] = [b for b in answer["blocks"] if b["type"] != "figure"]
            return answer
        with tempfile.TemporaryDirectory() as tmp:
            result = run(notes_pdf(Path(tmp) / "n.pdf"), Path(tmp) / "out", no_figures)
            html = result.html_path.read_text(encoding="utf-8")
            self.assertTrue((result.out_dir / "images" / "cover.png").exists())
            self.assertIn("background-image:url('images/cover.png')", html)

    def test_a_note_with_its_own_picture_uses_it_and_makes_no_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run(notes_pdf(Path(tmp) / "n.pdf"), Path(tmp) / "out")
            html = result.html_path.read_text(encoding="utf-8")
            self.assertFalse((result.out_dir / "images" / "cover.png").exists())
            self.assertIn("background-image:url('images/ai_illustration1.png')", html)

    def test_a_failed_design_call_uses_the_default(self):
        from unittest import mock

        from notes2html.vision import VisionError
        from tests.helpers import echo_text_ask

        def no_design(self, prompt, schema, name, force=False):
            """The fake text model, with a failing design call."""
            if schema is design.DESIGN_SCHEMA:
                raise VisionError("HTTP 500")
            return echo_text_ask(self, prompt, schema, name, force)
        with tempfile.TemporaryDirectory() as tmp:
            pdf = notes_pdf(Path(tmp) / "n.pdf")
            with mock.patch("tests.test_pipeline.echo_text_ask", no_design):
                result = run(pdf, Path(tmp) / "out")
            html = result.html_path.read_text(encoding="utf-8")
            self.assertIn("design-ai hd-illustrated ss-cards", html)
            self.assertTrue(any("default design is used" in r for r in result.review))


if __name__ == "__main__":
    unittest.main()
