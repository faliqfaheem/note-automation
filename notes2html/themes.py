"""Subjects: chosen by the PDF's folder under input/ (sejarah, matematik, ...).

A subject gives the page its badge and language, and tells the planner, writer and
designer what the note is about. It does not give the look: every page is styled
by the AI design (design.py). Adding a subject is one Theme line below plus the
folder input/<name>/.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT = "default"


@dataclass(frozen=True)
class Theme:
    """One subject.

    Attributes:
        name: Folder name under input/.
        label: Shown in the page header badge; "" for none.
        lang: The page's <html lang>.
        prompt_name: How the planner, writer and designer are told the subject.
    """
    name: str
    label: str
    lang: str
    prompt_name: str


THEMES = {t.name: t for t in (
    Theme(DEFAULT, "", "en", "not given - judge it from the notes"),
    Theme("sejarah", "Sejarah", "ms", "Sejarah (history)"),
    Theme("bahasa-melayu", "Bahasa Melayu", "ms", "Bahasa Melayu (language)"),
    Theme("bahasa-inggeris", "Bahasa Inggeris", "en", "Bahasa Inggeris (English language)"),
    Theme("matematik", "Matematik", "ms", "Matematik (mathematics)"),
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
