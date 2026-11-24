"""Subjects: chosen by the PDF's folder under input/ (sejarah, matematik, ...).

A subject gives the page its badge and language, and tells the planner, writer and
designer what the note is about. It no longer gives the look: every page is styled
by the AI design (design.py) - the fixed subject stylesheets were removed at the
user's request (2026-11-24).
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT = "default"


@dataclass(frozen=True)
class Theme:
    """One subject."""
    name: str      # folder name under input/
    label: str     # shown in the page header badge; "" for none
    lang: str      # <html lang>


THEMES = {t.name: t for t in (
    Theme(DEFAULT, "", "en"),
    Theme("sejarah", "Sejarah", "ms"),
    Theme("bahasa-melayu", "Bahasa Melayu", "ms"),
    Theme("bahasa-inggeris", "Bahasa Inggeris", "en"),
    Theme("matematik", "Matematik", "ms"),
)}


def get_theme(name: str | None) -> Theme:
    """The subject called `name` (None means the default).

    Raises:
        ValueError: No subject has that name.
    """
    key = (name or DEFAULT).strip().lower()
    if key not in THEMES:
        raise ValueError(f"unknown subject {name!r} - choose one of: {', '.join(sorted(THEMES))}")
    return THEMES[key]
