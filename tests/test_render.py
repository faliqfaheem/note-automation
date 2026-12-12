"""HTML: inline bold / italic / maths, and the whole document."""

import unittest

from notes2html.blocks import new_block
from notes2html.render import inline, render_document


class Inline(unittest.TestCase):
    """inline(): bold, italic and maths."""
    def test_bold_and_italic(self):
        self.assertEqual(inline("a **b** and *c*"), "a <strong>b</strong> and <em>c</em>")

    def test_maths_is_left_alone(self):
        self.assertEqual(inline(r"area \(a*b*c\) **x**"),
                         r"area \(a*b*c\) <strong>x</strong>")

    def test_html_is_escaped(self):
        self.assertEqual(inline("<script>1 < 2</script>"),
                         "&lt;script&gt;1 &lt; 2&lt;/script&gt;")


class Document(unittest.TestCase):
    """render_document: the whole page."""
    def test_headings_get_unique_anchors(self):
        blocks = [new_block("heading", level=1, text="Intro", page=1),
                  new_block("paragraph", text="Hello", page=1),
                  new_block("heading", level=2, text="Intro", page=2)]
        out = render_document("Notes", blocks)
        self.assertIn('<h2 id="intro">Intro</h2>', out)
        self.assertIn('<h3 id="intro-2">Intro</h3>', out)
        self.assertIn("<!-- page 2 -->", out)

    def test_title_heading_shown_once_and_sections_become_cards(self):
        # the Leftenan Adnan shape: one title heading over repeated section headings
        blocks = [new_block("heading", level=1, text="LEFTENAN ADNAN", page=1),
                  new_block("paragraph", text="**TEMA:** Keberanian", page=1),
                  new_block("heading", level=2, text="Persoalan", page=1),
                  new_block("paragraph", text="**1.Pengorbanan**", page=1),
                  new_block("heading", level=2, text="Watak", page=1),
                  new_block("heading", level=3, text="Watak Utama", page=1)]
        out = render_document("LEFTENAN ADNAN", blocks)
        self.assertEqual(out.count("LEFTENAN ADNAN"), 2)          # <title> and the header
        self.assertIn('<div class="intro">\n<p><strong>TEMA:</strong> Keberanian</p>\n</div>', out)
        self.assertIn('<section class="sec c1 lay-standard"><div class="sec-head">'
                      '<span class="sec-num">01</span><h2 id="persoalan">Persoalan</h2>', out)
        self.assertIn('<section class="sec c2 lay-standard">', out)
        self.assertIn('<h3 id="watak-utama">Watak Utama</h3>', out)
        self.assertIn('<p class="label"><strong>1.Pengorbanan</strong></p>', out)
        self.assertNotIn('<nav', out)                              # no navigation bar (user's choice)
        self.assertNotIn('href="#', out)
        self.assertEqual(out.count("<section"), out.count("</section>"))

    def test_lists_do_not_double_the_notes_own_markers(self):
        from notes2html.render import render_list
        # the kata kerja shapes: "-word" items, "i. word" items, "Salah:" inside a list
        self.assertEqual(render_list(["-Dia makan.", "– Dia tidur."], False),
                         "<ul><li>Dia makan.</li><li>Dia tidur.</li></ul>")
        out = render_list(["i. tidak berimbuhan", "ii. imbuhan meN"], True)
        self.assertEqual(out, '<ul><li class="own">i. tidak berimbuhan</li>'
                              '<li class="own">ii. imbuhan meN</li></ul>')       # no 1. 2. on top
        out = render_list(["Salah:", "-Dia bertemu rakannya.",
                           "Betul:", "-Dia bertemu dengan rakannya."], False)
        self.assertEqual(out.count('class="lead"'), 2)
        self.assertIn("<li>Dia bertemu rakannya.</li>", out)
        self.assertEqual(render_list(["Tambah", "Tolak"], True),
                         "<ol><li>Tambah</li><li>Tolak</li></ol>")
        self.assertIn("<li><strong>Lahir</strong>-Kampung</li>", render_list(["**Lahir**-Kampung"], False))

    def test_short_colon_lines_are_labels(self):
        out = render_document("N", [new_block("paragraph", text="1. MAKSUD:", page=1),
                                    new_block("paragraph", text="Ini ayat biasa yang panjang: " * 3, page=1)])
        self.assertIn('<p class="label">1. MAKSUD:</p>', out)
        self.assertEqual(out.count('class="label"'), 1)

    def test_subjects_give_the_badge_and_language_and_the_design_the_look(self):
        blocks = [new_block("paragraph", text="x", page=1)]
        plain = render_document("N", blocks)
        self.assertIn('<html lang="en">', plain)
        self.assertIn("design-ai", plain)                          # the default design
        sej = render_document("N", blocks, "sejarah")
        self.assertIn('<html lang="ms">', sej)
        self.assertIn('<div class="hero-badge">Sejarah</div>', sej)
        self.assertNotIn("#2563EB", sej)                           # the old Sejarah stylesheet is gone
        with self.assertRaises(ValueError):
            render_document("N", blocks, "geografi")

    def test_katex_only_when_there_is_maths(self):
        plain = render_document("N", [new_block("paragraph", text="x", page=1)])
        self.assertNotIn("katex", plain)
        maths = render_document("N", [new_block("equation", latex="E=mc^2", page=1)])
        self.assertIn("katex", maths)
        self.assertIn(r"\[E=mc^2\]", maths)

    def test_figure_without_a_file_is_not_rendered(self):
        out = render_document("N", [new_block("figure", caption="Leaf", page=1)])
        self.assertNotIn("<figure", out)
        out = render_document("N", [new_block("figure", caption="Leaf", page=1,
                                              src="images/p001_fig1.png")])
        self.assertIn('<img src="images/p001_fig1.png" alt="Leaf"', out)

    def test_table_header_row(self):
        out = render_document("N", [new_block("table", rows=[["A", "B"], ["1", "2"]],
                                              header_row=True, page=1)])
        self.assertIn("<thead><tr><th>A</th><th>B</th></tr></thead>", out)
        self.assertIn("<tbody><tr><td>1</td><td>2</td></tr></tbody>", out)


if __name__ == "__main__":
    unittest.main()
