"""Defaults and limits shared across the pipeline, in one place.

Geometry thresholds that only one module uses (crop padding, label sizes, ...) stay
next to the code they tune; this file holds what the command line, the prompts and
several modules agree on.
"""

# --- models ---------------------------------------------------------------------------------

DEFAULT_MODEL = "gpt-5.4"             # reading, planning, writing, design (NOTES_MODEL overrides)
DEFAULT_IMAGE_MODEL = "gpt-image-2"   # gpt-image-1 is not on this account (checked 2026-11-23)
WORKERS = 6                           # pages read / sections written at the same time

# --- input sizes ----------------------------------------------------------------------------

MAX_TEXT_LAYER_CHARS = 15_000   # a page's text layer sent with its image is cut here
MAX_NOTE_CHARS = 300_000        # the whole note must fit one planner call

# --- the user's note rules ------------------------------------------------------------------

MAX_EXAMPLES = 3                # worked examples in the WHOLE note when the run does not say
MAX_EXAMPLES_LIMIT = 30         # the most a run may ask for
SHORT_PAGES, SHORT_MAX_SECTIONS = 3, 5   # notes of 1-3 pages: at most 5 sections
SAME_ITEMS = 0.6                # share of a list's items also in a table = the same set
