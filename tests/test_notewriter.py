"""Planner and writer: graphs, written sections to blocks, picture rules, a note run."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from notes2html import notewriter, pipeline
from notes2html.blocks import new_block
from notes2html.graphs import GraphError, compile_expr, render_graph
from notes2html.images import ImageClient
from notes2html.render import inline
from tests import helpers
from tests.helpers import written
from notes2html.vision import TextClient, VisionClient
from tests.helpers import notes_pdf
from tests.test_pipeline import fake_ask


def graph(**over):
    """A graph spec as the writer gives it; `over` replaces fields."""
    spec = {"x_label": "t", "y_label": "y", "x_min": 0, "x_max": 12, "y_min": 0, "y_max": 0,
            "curves": [{"expr": "7*x", "label": "y = 7t"}], "points": []}
    spec.update(over)
    return spec


def picture(kind, **over):
    """A writer picture answer with a drawable graph; `over` replaces fields."""
    return helpers.picture(kind, **{"graph": graph(), **over})


class Graphs(unittest.TestCase):
    """Formulas compiled and drawn safely."""
    def test_formulas_as_people_write_them(self):
        x = np.array([2.0, 4.0])
        np.testing.assert_allclose(compile_expr("y = 7x")(x), [14, 28])
        np.testing.assert_allclose(compile_expr("0.5x^2")(x), [2, 8])
        np.testing.assert_allclose(compile_expr("3√(x)")(np.array([4.0])), [6])
        np.testing.assert_allclose(compile_expr("log10(x)")(np.array([100.0])), [2])
        self.assertTrue(np.isnan(compile_expr("12/x")(np.array([0.0]))[0]))

    def test_only_arithmetic_is_allowed(self):
        for bad in ('__import__("os")', "x.real", "open(1)", "().__class__", "[1][0]", "x if x else 1"):
            with self.subTest(bad), self.assertRaises(GraphError):
                compile_expr(bad)

    def test_svg_has_the_curve_points_and_escaped_labels(self):
        svg = render_graph(graph(points=[{"x": 2, "y": 14, "label": "<b>(2, 14)</b>"}]))
        self.assertTrue(svg.startswith("<svg") and svg.endswith("</svg>"))
        self.assertIn('class="g-curve"', svg)
        self.assertIn("&lt;b&gt;(2, 14)&lt;/b&gt;", svg)
        self.assertNotIn("<b>", svg)

    def test_each_graph_gets_its_own_clip(self):
        a, b = render_graph(graph()), render_graph(graph())
        self.assertNotEqual(a.split('clipPath id="')[1][:8], b.split('clipPath id="')[1][:8])

    def test_nothing_to_draw_is_an_error(self):
        with self.assertRaises(GraphError):
            render_graph(graph(curves=[{"expr": "sqrt(-1-x*x)", "label": ""}]))


class Writer(unittest.TestCase):
    """notewriter.to_blocks: one written section to page blocks."""
    def source(self):
        """The source blocks: a paragraph and a textbook figure."""
        fig = new_block("figure", caption="Rajah 1", page=2, src="images/p002_fig1.png")
        return [new_block("paragraph", text="y = 14 apabila x = 2", page=2), fig]

    def convert(self, *raws, examples=3):
        """A written section through to_blocks: (blocks, review)."""
        sec = {"title": "Ubahan langsung", "covers": [0, 1], "examples": [],
               "worked_examples": examples}
        blocks, review = notewriter.to_blocks({"blocks": list(raws)}, sec, 2, self.source(),
                                              notewriter._numbers("y = 14 apabila x = 2"), "section 1")
        return blocks, review

    def test_a_section_without_a_picture_is_fine(self):
        _, review = self.convert(written("paragraph", text="teks"))
        self.assertEqual(review, [])

    def test_every_kind_becomes_a_page_block(self):
        blocks, review = self.convert(
            written("paragraph", text="Dalam **ubahan langsung**, \\\\(y\\\\) berubah."),
            written("example", title="Contoh 1", question="Diberi y = 14 apabila x = 2.",
                    steps=["y = kx", "14 = 2k", ""], answer="k = 7"),
            written("picture", picture=picture("graph", caption="Graf")),
            written("picture", picture=picture("redraw", figure_block=1, caption="Baru",
                                               image_prompt="the leaf, autumn colours")),
            written("picture", picture=picture("illustration", image_prompt="a taxi", caption="Teksi")),
            written("picture", picture=picture("flow", nodes=[
                {"label": "A", "detail": "", "children": []}, {"label": "B", "detail": "", "children": []}])),
        )
        self.assertEqual([b["type"] for b in blocks],
                         ["heading", "paragraph", "example", "graph", "illustration", "illustration",
                          "diagram"])
        self.assertEqual(blocks[0]["level"], 2)
        self.assertIn("\\(y\\)", blocks[1]["text"])                  # doubled backslashes mended
        self.assertEqual(blocks[2]["steps"], ["y = kx", "14 = 2k"])
        self.assertEqual((blocks[4]["kind"], blocks[4]["reference"]), ("redraw", "images/p002_fig1.png"))
        self.assertNotIn("src", blocks[4])                            # the crop itself is never shown
        self.assertEqual(blocks[4]["title"], "Baru")
        self.assertFalse(blocks[5]["tag"] or blocks[6]["tag"])       # untagged in note mode
        self.assertEqual(review, [])

    def test_bad_pictures_are_reported_not_shown(self):
        blocks, review = self.convert(
            written("picture", picture=picture("redraw", figure_block=0, caption="")),
            written("picture", picture=picture("graph", caption="G",
                                               graph=graph(curves=[{"expr": "import os", "label": ""}]))))
        self.assertEqual([b["type"] for b in blocks], ["heading"])
        self.assertEqual(len(review), 2)

    def test_no_limit_on_diagrams(self):
        nodes = [{"label": "A", "detail": "", "children": []}, {"label": "B", "detail": "", "children": []}]
        blocks, review = self.convert(*[
            written("picture", picture=picture(k, nodes=nodes, caption=k))
            for k in ("mindmap", "timeline", "flow", "mindmap", "flow")])
        self.assertEqual([b["type"] for b in blocks].count("diagram"), 5)
        self.assertEqual(review, [])

    def test_citations_are_left_out(self):
        blocks, review = self.convert(
            written("paragraph", text="Sumber: https://www.prpm.my. Dicapai pada 3 Mac 2019."),
            written("callout", callout_kind="note", title="Rujukan",
                    text="Kamus Dewan, DBP, diakses pada 1 Jan 2020"),
            written("list", items=["Merdeka bermaksud bebas", "Sumber: www.dbp.gov.my"]),
            written("paragraph", text="Merdeka dicapai pada 31 Ogos 1957."))   # a fact, not a citation
        self.assertEqual([b["type"] for b in blocks], ["heading", "list", "paragraph"])
        self.assertEqual(blocks[1]["items"], ["Merdeka bermaksud bebas"])
        self.assertEqual(len(review), 2)

    def test_same_items_as_list_and_table_is_reported(self):
        rows = [["Tokoh", "Takrif"], ["Jamaluddin al-Afghani", "bebas"], ["Muhammad Abduh", "maju"]]
        _, review = self.convert(
            written("list", items=["Jamaluddin al-Afghani: bebas daripada penjajah",
                                   "Muhammad Abduh - maju melalui ilmu"]),
            written("table", rows=rows, header_row=True))
        self.assertIn("both a list and a table", review[0])
        _, review = self.convert(written("list", items=["Rakyat bersatu", "Ekonomi maju"]),
                                 written("table", rows=rows, header_row=True))
        self.assertEqual(review, [])

    def test_prompts_carry_the_users_rules(self):
        for phrase in ("Tahukah Anda", "exactly ONE section", "KBAT", "Dicapai pada",
                       "sections IN TOTAL", "WHOLE note", "model-answer section"):
            self.assertIn(phrase, notewriter.PLAN_PROMPT)
        for phrase in ("Merdeka = A + B + C", "Hijrah", "F+H+C", "Kesilapan Lazim", "as many as truly help",
                       "EITHER a table OR a card grid", "No bibliography",
                       "Target density", "exactly {n_examples}"):
            self.assertIn(phrase, notewriter.WRITE_PROMPT)

    def test_examples_over_the_sections_share_are_left_out(self):
        ex = [written("example", title=f"Contoh {i}", question="Diberi y = 14 apabila x = 2.",
                      steps=["k = 7"]) for i in (1, 2)]
        blocks, review = self.convert(*ex, examples=1)
        self.assertEqual([b["type"] for b in blocks], ["heading", "example"])
        self.assertIn("left out - over the plan's 1", review[0])

    def test_the_whole_note_has_at_most_three_examples(self):
        secs = [{"title": t, "worked_examples": n} for t, n in (("A", 2), ("B", 0), ("C", 2), ("D", 1))]
        review = notewriter.share_examples(secs)
        self.assertEqual([s["worked_examples"] for s in secs], [2, 0, 1, 0])
        self.assertIn("C; D", review[0])
        self.assertEqual(notewriter.share_examples([{"title": "A", "worked_examples": 3}]), [])

    def test_the_example_limit_is_shared_out(self):
        self.assertEqual(notewriter.MAX_EXAMPLES, 3)
        secs = [{"title": t, "worked_examples": 4} for t in "ABC"]
        review = notewriter.share_examples(secs, 10)
        self.assertIn("more than 10", review[0])
        self.assertTrue(review[0].endswith(": C"))
        self.assertEqual([s["worked_examples"] for s in secs], [4, 4, 2])

    def test_the_subject_is_in_both_prompts(self):
        blocks = [new_block("paragraph", text=f"teks {i}", page=i) for i in range(1, 11)]
        prompt = notewriter.plan_prompt(blocks, "matematik", max_examples=10)
        self.assertIn("Subject: Matematik (mathematics)", prompt)
        self.assertIn("10 worked examples AT MOST", prompt)
        self.assertIn("3 worked examples AT MOST", notewriter.plan_prompt(blocks, "sejarah"))
        self.assertIn("redraw", notewriter.WRITE_PROMPT)
        for phrase in ("restyle", "keep", "Add a picture only where it really helps"):
            self.assertIn(phrase, notewriter.WRITE_PROMPT)
        plan = {"sections": [{"title": "A", "goal": "", "covers": [0], "must_include": [],
                              "examples": [], "worked_examples": 0, "pictures": []}]}
        self.assertIn("Subject: Sejarah (history)", notewriter.write_prompt(plan, 0, blocks, "sejarah"))

    def test_two_tables_of_the_same_items_are_reported(self):
        rows = [["Tokoh", "Takrif"], ["Gandhi", "bebas"], ["Mandela", "sama rata"]]
        _, review = self.convert(written("table", rows=rows),
                                 written("table", rows=[["Tokoh", "Negara"], ["Gandhi", "India"],
                                                        ["Mandela", "Afrika Selatan"]]))
        self.assertIn("two tables", review[0])

    def one(self, pic, caption="Rajah 1"):
        """One picture answer through to_blocks: (blocks, review)."""
        src = self.source()
        src[1]["caption"] = caption
        sec = {"title": "Tokoh", "covers": [0, 1], "examples": [], "worked_examples": 0}
        blocks, review = notewriter.to_blocks({"blocks": [written("picture", picture=pic)]}, sec, 2,
                                              src, set(), "s1")
        return blocks, review

    def test_real_people_and_events_are_restyled(self):
        blocks, review = self.one(picture("restyle", figure_block=1, caption="Tunku Abdul Rahman",
                                          image_prompt="Tunku raising his hand at Stadium Merdeka"))
        self.assertEqual((blocks[1]["kind"], blocks[1]["reference"]), ("restyle", "images/p002_fig1.png"))
        self.assertEqual(review, [])
        # the writer said redraw, but it is a real person or a real photo: restyled, never redrawn
        for caption, prompt in (("Perdana Menteri", "Tun Dr. Mahathir giving a speech"),
                                ("Istana Negara", "the royal palace in Kuala Lumpur")):
            blocks, review = self.one(picture("redraw", figure_block=1, caption=caption,
                                              image_prompt=prompt))
            self.assertEqual(blocks[1]["kind"], "restyle", caption)
            self.assertIn("restyled", review[0])
        # a NEW illustration of a real person is never invented
        blocks, review = self.one(picture("illustration", caption="Tunku Abdul Rahman",
                                          image_prompt="Tunku Abdul Rahman raising his hand"))
        self.assertEqual([b["type"] for b in blocks], ["heading"])
        self.assertIn("never invented", review[0])
        # an ordinary person is still redrawn
        blocks, _ = self.one(picture("redraw", figure_block=1, caption="Seorang tukang masak",
                                     image_prompt="a cook measuring rice"))
        self.assertEqual(blocks[1]["kind"], "redraw")

    def test_flags_emblems_and_maps_are_kept_exactly(self):
        blocks, review = self.one(picture("keep", figure_block=1, caption="Jalur Gemilang"))
        self.assertEqual((blocks[1]["type"], blocks[1]["src"]), ("figure", "images/p002_fig1.png"))
        self.assertEqual(review, [])
        for kind, caption in (("restyle", "Bendera Persekutuan Tanah Melayu"),
                              ("redraw", "Peta Tanah Melayu 1909"), ("restyle", "Jata Negara")):
            blocks, review = self.one(picture(kind, figure_block=1, caption=caption,
                                              image_prompt="the picture"))
            self.assertEqual(blocks[1]["type"], "figure", caption)
            self.assertIn("kept exactly", review[0])

    def test_a_wrong_figure_number_becomes_a_new_illustration(self):
        blocks, review = self.one(picture("redraw", figure_block=0, caption="Murid menggariskan kata kunci",
                                          image_prompt="a student underlining keywords in a question"))
        self.assertEqual((blocks[1]["type"], blocks[1]["kind"]), ("illustration", "illustration"))
        self.assertEqual(blocks[1]["image_prompt"], "a student underlining keywords in a question")
        self.assertIn("drawn as a new illustration", review[0])
        # the caption is the description when the writer gave none
        blocks, _ = self.one(picture("keep", figure_block=99, caption="Pasar pagi"))
        self.assertEqual(blocks[1]["image_prompt"], "Pasar pagi")
        # still never a real person
        blocks, review = self.one(picture("restyle", figure_block=0, caption="Tunku Abdul Rahman",
                                          image_prompt="Tunku Abdul Rahman at Stadium Merdeka"))
        self.assertEqual([b["type"] for b in blocks], ["heading"])
        self.assertIn("never invented", review[0])

    def test_new_illustrations_never_draw_flags_or_emblems(self):
        blocks, review = self.one(picture("illustration", caption="Bendera dan bangunan kerajaan",
                                          image_prompt="the Malaysian flag in front of a government building"))
        self.assertTrue(blocks[1]["image_prompt"].endswith(notewriter.NO_EXACT_THINGS))
        self.assertIn("drawn without flags", review[0])

    def test_lambang_means_symbol_unless_it_is_an_emblem(self):
        for exact in ("Lambang negara Malaysia", "Jata Negara", "Bendera Sabah", "Peta Tanah Melayu"):
            self.assertTrue(notewriter.EXACT_THING.search(exact), exact)
        for plain in ("Istana Kehakiman di Putrajaya sebagai lambang badan kehakiman",
                      "Istana Negara melambangkan kedaulatan", "Masjid sebagai lambang negara Islam"):
            self.assertFalse(notewriter.EXACT_THING.search(plain), plain)

    def test_titles_mark_real_people(self):
        for named in ("Tun Dr. Mahathir", "Sultan Abu Bakar", "Prime Minister Nehru",
                      "Tan Sri Ghazali", "Dato' Onn", "Mahatma Gandhi", "Leftenan Adnan"):
            self.assertTrue(notewriter.REAL_PERSON.search(named), named)
        for plain in ("a cook in a kitchen", "Kesultanan Melaka", "raja-raja Melayu", "Tuntutan"):
            self.assertFalse(notewriter.REAL_PERSON.search(plain), plain)

    def test_titles_are_just_the_topic(self):
        cases = {"Nota Ringkas dan Berfokus SPM: Karangan Umum Bahagian B": "Karangan Umum",
                 "Nota Ringkas 2.1 Matriks": "2.1 Matriks",
                 "Nota Ringkas SPM: 1.1 Konsep Kedaulatan": "1.1 Konsep Kedaulatan",
                 "Nota Ringkas SPM Sejarah: Konsep Kedaulatan": "Konsep Kedaulatan",
                 "Karangan (Kertas 1)": "Karangan",
                 "Mantap: Karangan Umum Bahagian B SPM": "Karangan Umum",
                 "Mantap SPM: 2.1 Matriks": "2.1 Matriks",
                 "Nota Ringkas Matematik SPM: 2.1 Matriks": "2.1 Matriks"}
        for raw, want in cases.items():
            self.assertEqual(notewriter.clean_title(raw), want, raw)
        for kept in ("Bab 1: Ubahan Langsung", "Notasi Saintifik: Asas", "Sejarah Malaysia Moden",
                     "Andaian dan Hipotesis", "Nota Ringkas"):           # nothing left: kept
            self.assertEqual(notewriter.clean_title(kept), kept)

    def test_a_new_example_is_noted(self):
        _, review = self.convert(written("example", title="Contoh 2",
                                         question="Diberi y = 45 apabila x = 9.", steps=["k = 5"]))
        self.assertIn("is new", review[0])

    def test_examples_numbered_across_the_note_and_title_cleaned(self):
        blocks = [new_block("example", title=t) for t in ("Contoh 1", "Contoh 1: Graf", "Latihan")]
        notewriter.number_examples(blocks)
        self.assertEqual([b["title"] for b in blocks], ["Contoh 1", "Contoh 2: Graf", "Latihan"])
        self.assertEqual(notewriter.clean_title("Nota Baharu Bab 1: Ubahan"), "Bab 1: Ubahan")
        for label in ("Nota Ringkas Berstruktur: ", "Nota Ringkas - ", "Ringkasan Nota: ",
                      "Study Notes: ", "Nota Ringkas SPM Sejarah: ", "Nota Ringkas dan Berfokus SPM: "):
            self.assertEqual(notewriter.clean_title(label + "Pengertian Kemerdekaan"),
                             "Pengertian Kemerdekaan")
        for kept in ("Nota Ringkas Sejarah", "Bab 1: Ubahan Langsung", "Notasi Saintifik: Asas"):
            self.assertEqual(notewriter.clean_title(kept), kept)

    def test_bold_can_span_maths(self):
        self.assertEqual(inline("**y berubah dengan \\(x\\)**"),
                         "<strong>y berubah dengan \\(x\\)</strong>")
        self.assertEqual(inline("\\(a*b*c\\) dan *ini*"), "\\(a*b*c\\) dan <em>ini</em>")


class NoteRun(unittest.TestCase):
    """make_note with a faked planner and writer."""
    def fake_text(self, prompt, schema, name, force=False):
        """The fake planner (name "plan") and writer."""
        if name == "plan":
            return {"title": "Nota Baharu Fotosintesis", "sections": [
                {"title": "Apa itu fotosintesis", "goal": "faham", "covers": [0, 1, 2],
                 "must_include": ["klorofil"], "examples": [], "worked_examples": 1,
                 "pictures": ["graf"]},
                {"title": "Daun", "goal": "faham", "covers": [3, 4], "must_include": [],
                 "examples": [], "worked_examples": 1, "pictures": []}]}
        return {"blocks": [
            written("paragraph", text="Tumbuhan menukar tenaga cahaya."),
            written("example", title="Contoh 1", question="Q", steps=["s"], answer="A"),
            written("picture", picture=picture("graph", caption="Graf")),
            written("picture", picture=picture("illustration", image_prompt="a leaf", caption="Daun")),
        ]}

    def test_note_mode_builds_a_new_page(self):
        import pymupdf
        png = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4), False).tobytes("png")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(VisionClient, "ask", fake_ask), \
                mock.patch.object(TextClient, "ask", self.fake_text), \
                mock.patch.object(ImageClient, "generate", return_value=png):
            result = pipeline.convert(notes_pdf(Path(tmp) / "n.pdf"), Path(tmp) / "out",
                                      log=lambda *_: None)
            html = result.html_path.read_text(encoding="utf-8")
            self.assertIn("<title>Fotosintesis</title>", html)
            self.assertIn("Tumbuhan menukar tenaga cahaya.", html)
            self.assertIn("Contoh 2", html)                      # numbered across sections
            self.assertIn('<figure class="graph">', html)
            self.assertNotIn("Dijana AI", html)
            self.assertNotIn("AI-generated", html)
            names = sorted(p.name for p in (result.out_dir / "images").iterdir())
            self.assertEqual(names, ["ai_illustration1.png", "ai_illustration2.png"])  # unused crops removed


if __name__ == "__main__":
    unittest.main()
