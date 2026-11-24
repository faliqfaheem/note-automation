"""Blocks: page answers checked, the text layer as blocks, pages joined."""

import unittest

from notes2html.blocks import check_page, join_pages, new_block, text_layer_blocks


def line(text, size=11, bold=False, block=0, y=100):
    """A text-layer line as pdf_pages.read_text gives it."""
    return {"text": text, "size": size, "bold": bold, "bbox": (72, y, 400, y + 12), "block": block}


class CheckPage(unittest.TestCase):
    """check_page: the model's page answer cleaned and checked."""
    def test_figure_ids_outside_the_page_are_dropped(self):
        result = {"unreadable": False, "blocks": [
            {"type": "figure", "figure_ids": [1, 9], "caption": "Leaf"},
            {"type": "figure", "figure_ids": [7], "caption": "Root"},
        ]}
        blocks, issues = check_page(result, 3, box_count=2)
        self.assertEqual([b["figure_ids"] for b in blocks], [[1]])
        self.assertEqual(blocks[0]["page"], 3)
        self.assertEqual(len(issues), 3)   # bad id, bad id, figure left out

    def test_unreadable_page_is_reported(self):
        blocks, issues = check_page({"unreadable": True, "blocks": []}, 5, 0)
        self.assertEqual(blocks, [])
        self.assertIn("page 5", issues[0])

    def test_heading_level_is_clamped(self):
        blocks, _ = check_page({"blocks": [{"type": "heading", "level": 9, "text": "T"}]}, 1, 0)
        self.assertEqual(blocks[0]["level"], 4)


class TextLayer(unittest.TestCase):
    """text_layer_blocks: the PDF text layer as blocks (used when a page call fails)."""
    def test_headings_lists_and_paragraphs(self):
        lines = [line("Big Title", size=22, block=0, y=80),
                 line("First line of a", block=1, y=120),
                 line("para-", block=1, y=135),
                 line("graph continues.", block=1, y=150),
                 line("- one", block=2, y=180),
                 line("- two", block=2, y=195),
                 line("1. first", block=3, y=220)]
        blocks = text_layer_blocks(lines, 1)
        self.assertEqual([b["type"] for b in blocks], ["heading", "paragraph", "list", "list"])
        self.assertEqual(blocks[0]["level"], 1)
        self.assertEqual(blocks[1]["text"], "First line of a paragraph continues.")
        self.assertEqual(blocks[2]["items"], ["one", "two"])
        self.assertTrue(blocks[3]["ordered"])


class JoinPages(unittest.TestCase):
    """join_pages: pages joined into one list of blocks."""
    def test_paragraph_split_by_a_page_break_is_joined(self):
        p1 = [new_block("paragraph", text="The leaf is", page=1)]
        p2 = [new_block("paragraph", text="green.", page=2, continues_previous_page=True),
              new_block("paragraph", text="Next.", page=2)]
        out = join_pages([p1, p2])
        self.assertEqual([b["text"] for b in out], ["The leaf is green.", "Next."])

    def test_not_joined_without_the_flag(self):
        p1 = [new_block("paragraph", text="A.", page=1)]
        p2 = [new_block("paragraph", text="B.", page=2)]
        self.assertEqual(len(join_pages([p1, p2])), 2)


if __name__ == "__main__":
    unittest.main()
