"""The review.txt rules in checks.py."""

import unittest

from notes2html import checks
from notes2html.blocks import new_block


def b(type_, page=1, **fields):
    """A block on `page`."""
    return new_block(type_, page=page, **fields)


def H(level, text, page=1):
    """A heading block."""
    return b("heading", page, level=level, text=text)


def P(text, page=1):
    """A paragraph block."""
    return b("paragraph", page, text=text)


def L(items, page=1):
    """A list block."""
    return b("list", page, items=items)


class Structure(unittest.TestCase):
    """Heading levels and empty sections."""
    def test_heading_level_jump(self):
        self.assertEqual(len(checks.check_heading_levels([H(1, "T"), H(3, "Deep")])), 1)
        self.assertEqual(checks.check_heading_levels([H(1, "T"), H(2, "S"), H(3, "s"), H(2, "S2")]), [])

    def test_empty_section(self):
        blocks = [H(1, "T"), H(2, "Kosong"), H(2, "Ada"), P("isi")]
        out = checks.check_empty_sections(blocks)
        self.assertEqual(len(out), 1)
        self.assertIn("Kosong", out[0])
        self.assertEqual(checks.check_empty_sections([H(1, "T"), H(2, "S"), H(3, "s"), P("x")]), [])

    def test_duplicated_text(self):
        line = "Plants convert light energy into chemical energy."
        self.assertEqual(len(checks.check_duplicates([P(line), P(line, page=2)])), 1)
        self.assertEqual(checks.check_duplicates([P("Salah:"), P("Salah:")]), [])   # short


class Content(unittest.TestCase):
    """Duplicates, tables and LaTeX."""
    def test_ragged_table(self):
        self.assertEqual(len(checks.check_tables([b("table", rows=[["a", "b"], ["c"]])])), 1)
        self.assertEqual(checks.check_tables([b("table", rows=[["a", "b"], ["c", "d"]])]), [])

    def test_broken_maths(self):
        self.assertEqual(len(checks.check_latex([b("equation", latex=r"\frac{a}{b")])), 1)
        self.assertEqual(len(checks.check_latex([b("equation", latex=r"\left( x")])), 1)
        self.assertEqual(len(checks.check_latex([P(r"luas \(a^2 ialah")])), 1)
        self.assertEqual(checks.check_latex([b("equation", latex=r"\frac{a}{b} \{x\}"),
                                             P(r"luas \(\pi r^2\)")]), [])

if __name__ == "__main__":
    unittest.main()
