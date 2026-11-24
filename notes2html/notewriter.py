"""A new, better study note written from the PDF, not a copy of it.

Steps (after the pages are read, pass 2, and cached):

1. plan   one text-only call: the planner sees every block of the original,
          numbered, and designs a new note - sections in teaching order, what each
          must explain, which worked examples and pictures it needs (PLAN_SCHEMA).
2. write  one text-only call per section, in parallel: the writer gets the plan
          and that section's source blocks and writes it at SPM level - clear
          explanation, key points, worked examples with step-by-step solutions,
          no exercises - as JSON blocks (WRITE_SCHEMA), never HTML.
3. code   turns the answer into page blocks: graphs are drawn by code from the
          formulas the writer gives (graphs.py), timelines / flows / mind maps by
          diagrams.py; illustrations and redraws are left for the image model
          (images.py). A textbook figure is not copied (the user's rules):
          - redraw: ordinary scenes and people - a new picture from it (other colours,
            people, style), same meaning;
          - restyle: real people, real event photos, documents, artefacts, real places -
            the same picture (same people, scene, colours) in another art style; if the
            image model refuses, the original is shown;
          - keep: flags, emblems, logos, maps - shown exactly as they are.

The writer may explain beyond the PDF (the user chose this, untagged). Code
still reports, in review.txt only: source blocks no section used, worked
examples whose numbers are not in the PDF, and pictures that could not be drawn.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from .blocks import new_block
from .graphs import GraphError, render_graph
from .pdf_pages import words
from .vision import VisionError

MAX_NOTE_CHARS = 300_000
NUMBER = re.compile(r"\d+(?:\.\d+)?")      # "2, 4" is two numbers, not 2.4
# A title before a capitalised name = a real person ("Tun Dr. Mahathir", "Sultan Abu Bakar",
# "Prime Minister Nehru"): such a picture is never redrawn or drawn by the image model.
# Pictures whose exact look is the fact: shown as they are, never sent to the image model.
# "lambang" alone means "symbol" ("Istana Kehakiman sebagai lambang badan kehakiman" = a
# building as a symbol): only "lambang negara / negeri / kebesaran / rasmi / parti" is an emblem.
EXACT_THING = re.compile(r"\b(bendera|flag|jata|(?<!sebagai )lambang\s+(?:negara|negeri|kebesaran|"
                         r"rasmi|parti|persekutuan)|logo|emblem|crest|coat of arms|mohor|cop|"
                         r"peta|map)s?\b", re.I)
# Real historical material: restyled (same picture, another art style), never redrawn.
NO_EXACT_THINGS = (" Do not show any flag, national emblem, crest, coat of arms, logo or map "
                   "anywhere in the picture.")
REAL_THING = re.compile(r"\b(dokumen|document|perjanjian|treaty|agreement|manuskrip|manuscript|"
                        r"surat|letter|artifak|artefact|artifact|arkib|archive|gambar sebenar|"
                        r"photograph|foto|istana|palace|masjid|mosque|bangunan|monumen|monument|"
                        r"tugu|perhimpunan|assembly|pengisytiharan|proclamation)\b", re.I)
REAL_PERSON = re.compile(
    r"(?<![\w'])(Tun|Tunku|Tengku|Tan Sri|Puan Sri|Toh Puan|Datuk|Dato'?|Datin|Sultan|Tuanku|"
    r"Raja|Yang di-Pertuan|Sir|Dr\.?|Presiden|President|Perdana Menteri|Prime Minister|"
    r"Ketua Menteri|Chief Minister|Mahatma|Leftenan|Lieutenant|Laksamana|Admiral)\s+[A-Z]")
MAX_EXAMPLES = 3       # worked examples in the WHOLE note by default; each run may ask for another
SUBJECT_NAMES = {"sejarah": "Sejarah (history)", "bahasa-melayu": "Bahasa Melayu (language)",
                 "bahasa-inggeris": "Bahasa Inggeris (English language)",
                 "matematik": "Matematik (mathematics)"}
SHORT_PAGES, SHORT_MAX_SECTIONS = 3, 5     # notes of 1-3 pages: at most 5 sections (user's rule)
# a bibliography line (the user's rule: no citations in the note): a URL, a line opening
# "Sumber:", or an access date. Not "dicapai pada" alone - it also means "achieved on".
CITATION = re.compile(r"https?://|www\.|^\W*(sumber|rujukan|source|reference)s?\s*:"
                      r"|\b(diakses|dilayari)\s+pada\b|\baccessed\s+on\b|\bretrieved\s+from\b",
                      re.I)
SAME_ITEMS = 0.6                           # share of a list's items also in a table = the same set


def is_citation(text: str) -> bool:
    """True for a source citation (URL, "Dicapai pada ...")."""
    return bool(CITATION.search(text or ""))


def _same_items(items, rows) -> bool:
    """True when most list items open with words that are also a cell of the table."""
    cells = {" ".join(words(c.lower())) for row in rows for c in row if c.strip()}
    # the item's name: before ":" "(" or a spaced dash (not the hyphen in "al-Afghani")
    heads = [" ".join(words(re.split(r"[:(]|\s[-–]\s", i, maxsplit=1)[0].lower()))
             for i in items if i.strip()]
    heads = [h for h in heads if h]
    return len(heads) >= 2 and sum(h in cells for h in heads) >= SAME_ITEMS * len(heads)


def _same_table(a, b) -> bool:
    """True when two tables list mostly the same things in their first column."""
    first = [" ".join(words(r[0].lower())) for r in a if r and r[0].strip()]
    return _same_items(first, b)

PLAN_PROMPT = """\
You are an experienced Malaysian secondary-school teacher. Below is a chapter of study
notes ({pages} PDF pages), transcribed page by page; every block is numbered [i] with its
page. Subject: {subject}. Plan a NEW, better study note for SPM students on the same content.

The new note must:
- teach the content clearly and in a logical order, at SPM level: not too short, not too long;
- explain each idea clearly; worked examples only where they matter most (see below);
- leave out exercises and practice questions ("Latih Kendiri", "Praktis", "Self Practice",
  "Mobilisasi Minda" activities and the like) - their ideas may be explained instead, and a
  practice question may be turned into a worked example with a full solution;
- be written in the same language as the notes.

Fidelity - leave nothing out:
- Keep every official textbook term (kata kunci), definition, date, name and keyword exactly
  as the notes write them: SPM marking schemes need the exact terms.
- Keep every sidebar and small detail: "INFO", "Tahukah Anda?", "Glosari", footnotes, and the
  official titles and roles of people (e.g. "Ketua Menteri Sabah pertama", "Pemimpin Parti
  PESAKA"). These are frequent Paper 1 (objektif) questions. Put each in the section it belongs to.
- Every block of the notes must be covered by a section, unless it is an exercise, an
  activity, a repetition or a bibliography.
- Leave out bibliographies: academic source citations, book titles with publishers, URLs
  and access dates (e.g. "Sumber: ... Dicapai pada ..."). The facts they support stay.
- Where the notes list items one after another, group them into logical categories (by
  region, era, type, process ...) to help memory.
- Each worked example of the notes goes in exactly ONE section - never in two.

Proportion - no bloat:
- Match the number of sections to the length of the notes. Short notes (1-3 PDF pages): 4 to 5
  sections IN TOTAL, never more. Longer notes: more, but only as many as the content needs.
- {max_examples} worked examples AT MOST across the WHOLE note (not one per section by habit). Put
  them on the highest-yield exam concepts and KBAT; a section without one is fine.
- No separate "how to answer SPM" / model-answer section - the worked examples already show it.
- If the topic has KBAT potential (ikhtibar, application in daily life, evaluation), add a
  short, practical KBAT part: its own last section only if the section limit allows,
  otherwise at the end of the last section.

Return:
- title: the new note's title, in the notes' language.
- sections, in teaching order. For each:
  - title: the section heading.
  - goal: one sentence: what the student should understand after this section.
  - covers: numbers of the source blocks the section is built from.
  - must_include: the key facts, definitions, formulas and terms it must explain (short phrases).
  - examples: numbers of source blocks that are worked examples to include, or practice
    questions to turn into worked examples.
  - worked_examples: how many worked examples this section shows (0 for most sections; the
    whole note has at most {max_examples}).
  - pictures: ONLY pictures that really help the student understand or remember this section
    (short descriptions): a graph of a relationship, a diagram, a new real-life illustration, or
    a textbook figure (by its block number) - redrawn, restyled or kept as the writer's rules say.
    A section needs no picture when words, a table or a diagram already do the job: [] is fine.
- Use every important idea of the notes. Leaving out exercises, activities and repetition is fine.
- Fields that do not apply: "" or [].

The notes:
<<<
{notes}
>>>"""

PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "title": {"type": "string"},
        "sections": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "title": {"type": "string"}, "goal": {"type": "string"},
                "covers": {"type": "array", "items": {"type": "integer"}},
                "must_include": {"type": "array", "items": {"type": "string"}},
                "examples": {"type": "array", "items": {"type": "integer"}},
                "worked_examples": {"type": "integer"},
                "pictures": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title", "goal", "covers", "must_include", "examples",
                         "worked_examples", "pictures"]}},
    },
    "required": ["title", "sections"],
}

WRITE_PROMPT = """\
You are an experienced Malaysian secondary-school teacher writing ONE section of a new
study note for SPM students. Subject: {subject}. Write in the same language as the source notes (Bahasa
Melayu notes -> Bahasa Melayu).

The whole note (for context):
{outline}

Write this section:
Title: {title}
Goal: {goal}
Must include: {must}
Worked examples: exactly {n_examples} (0 = write no example block)
Pictures suggested: {pictures}

Source material for this section (numbered blocks of the original notes):
<<<
{source}
>>>
{figures}
Return the section as blocks, in order:
- heading: a subheading inside the section (level 3, or 4 under a 3). Do not repeat the section title.
- paragraph: clear explanation. **bold** for key terms, \\( ... \\) for inline maths.
- list: key points (ordered = true for steps in order).
- table: rows of cells; header_row = true when the first row is a header.
- equation: an important formula on its own line, LaTeX in latex, no delimiters.
- callout: callout_kind = definition, note, tip (an SPM exam tip), warning (a common mistake)
  or example; title and text.
- example: a worked example. title (e.g. "Contoh 1"), question, steps (one string per step,
  showing the working, \\( ... \\) for maths), answer (the final answer). Keep the numbers of
  examples taken from the source exactly; you may add new examples. Check every calculation.
- picture: picture.kind =
  - graph: drawn by code from formulas. picture.graph: x_label, y_label, x_min, x_max,
    y_min, y_max (y_min = y_max = 0: automatic), curves (expr: a formula in x with the
    numbers filled in, e.g. "7*x", "0.5*x**2", "3*sqrt(x)", "12/x"; label), points
    (x, y, label) for marked values. Use it for any relationship between quantities.
  - timeline / flow / mindmap: drawn by code from picture.nodes (label, detail, children).
  - redraw: a NEW picture by the image model, made from a textbook figure listed above
    (picture.figure_block = its number). It must not be a copy: other colours, other setting or
    drawing style, and other ORDINARY, unnamed people (gender, face, clothes) - but it shows the
    same thing, so it still fits the content. A named story character keeps who they are (age,
    gender); only the style changes. picture.image_prompt = an English description of what the
    picture shows and what to change.
  - restyle: a textbook figure listed above that shows something REAL - a named person (a
    leader, a historical figure), a real event photo, a document, an artefact, a real building
    or place: picture.figure_block = its number. The image model redraws the SAME picture in a
    different art style; people stay exactly who they are. picture.image_prompt = an English
    description of what the picture shows (who, where, when).
  - keep: a textbook flag, emblem / crest / logo or map listed above: picture.figure_block =
    its number. Shown exactly as it is, because its exact design is the fact.
  - illustration: a new picture from an image model, for a real-life situation, object or
    scene. picture.image_prompt = an English description; it must contain no text, numbers
    or labels. Never for graphs, measurements or anything that must be exact.
  picture.caption = a short caption in the notes' language.
Rules:
- A student studying alone must understand it. You may explain beyond the source and add
  SPM tips. No exercises or questions without full worked solutions.
- Fidelity: keep every textbook term (kata kunci), definition, date, name, number and the
  official title or role of every person exactly as the source writes them - never
  paraphrase a term the marking scheme needs. Include every "INFO", "Tahukah Anda?",
  "Glosari" and footnote of the source (as a callout or in the text).
- No bibliography: never write source citations, book titles with publishers, URLs or
  access dates ("Sumber: ... Dicapai pada ...") - only the facts.
- Each block has ONE job; never repeat the same facts in several blocks of this section:
  - the first paragraph: 2-3 sentences of big-picture context only, not a list of all the facts;
  - the core facts in ONE structured format only: EITHER a table OR a card grid (subheadings
    with short paragraphs, or a list of "Name: detail" items) OR a bullet list - never two of
    them for the same facts, and never two tables of the same facts;
  - table: ONLY for side-by-side comparisons, classifications or term-to-meaning pairs;
  - timeline / flow / mindmap: as many as truly help (you decide), each only where it shows a sequence,
    hierarchy or relationship - short labels, never a copy of text already written.
- Keep it lean. Target density: a short intro -> ONE structured format (e.g. one table) ->
  the callouts. Add nothing that only restates.
- Only use what fits the subject:
  - equation and \\( ... \\) maths ONLY for real mathematical, scientific or accounting
    formulas. Never turn a humanities or language idea into a fake formula
    (e.g. never "Merdeka = A + B + C").
  - timeline ONLY for distinct events at different times. Two forms of the same date (e.g.
    the Gregorian and Hijrah dates of one day) are one event, never two steps.
  - worked examples: in mathematics and science, step-by-step working with the formula used
    and units in the answer. In humanities and languages, a model exam answer whose steps
    show Fakta + Huraian + Contoh (F+H+C), or the KBAT reasoning.
- Add short callouts from real SPM exam pitfalls of this topic: tip titled "Tip SPM" and
  warning titled "Kesilapan Lazim" (in the notes' language).
- Textbook figures (numbers ONLY from the list above; no list = none): real people, real
  events, documents, artefacts, real places -> restyle; flags, emblems, logos, maps -> keep;
  ordinary scenes and people -> redraw. Never ask for a NEW illustration of a real, named
  person. For anything exact, a code graph or diagram.
- Add a picture only where it really helps the student understand or remember (you decide);
  a section without a picture is fine. No decorative pictures.
- Before answering, check: every term, date, title and INFO box of the source is in; no fact
  is repeated across paragraphs, lists and tables; every equation, timeline and diagram truly
  fits this subject.
- Fields that do not apply: "" for strings, [] for arrays, false, 0, "none" for
  callout_kind and picture.kind."""

_STR, _INT, _NUM, _BOOL = {"type": "string"}, {"type": "integer"}, {"type": "number"}, {"type": "boolean"}
_STRS = {"type": "array", "items": _STR}


def _obj(**props):
    """A strict JSON-schema object: every property required, nothing extra."""
    return {"type": "object", "additionalProperties": False, "properties": props,
            "required": list(props)}


_GRAPH = _obj(x_label=_STR, y_label=_STR, x_min=_NUM, x_max=_NUM, y_min=_NUM, y_max=_NUM,
              curves={"type": "array", "items": _obj(expr=_STR, label=_STR)},
              points={"type": "array", "items": _obj(x=_NUM, y=_NUM, label=_STR)})
_PICTURE = _obj(kind={"type": "string", "enum": ["none", "graph", "timeline", "flow", "mindmap",
                                                 "redraw", "restyle", "keep", "illustration"]},
                caption=_STR, figure_block=_INT, image_prompt=_STR,
                nodes={"type": "array", "items": _obj(label=_STR, detail=_STR, children=_STRS)},
                graph=_GRAPH)
_BLOCK = _obj(type={"type": "string", "enum": ["heading", "paragraph", "list", "table", "equation",
                                              "callout", "example", "picture"]},
              level=_INT, text=_STR, items=_STRS, ordered=_BOOL,
              rows={"type": "array", "items": _STRS}, header_row=_BOOL, latex=_STR,
              callout_kind={"type": "string", "enum": ["none", "definition", "note", "tip",
                                                       "warning", "example"]},
              title=_STR, question=_STR, steps=_STRS, answer=_STR, picture=_PICTURE)
WRITE_SCHEMA = _obj(blocks={"type": "array", "items": _BLOCK})


def describe(blocks: list[dict]) -> str:
    """The note as numbered lines for the planner and writer: `[i] p3 heading 2: text`."""
    out = []
    for i, b in enumerate(blocks):
        kind, head = b["type"], f"[{i}] p{b.get('page', '?')}"
        if kind == "heading":
            out.append(f"{head} heading {b['level']}: {b['text']}")
        elif kind == "paragraph":
            out.append(f"{head} paragraph: {b['text']}")
        elif kind == "list":
            out.append(f"{head} {'numbered ' if b['ordered'] else ''}list:")
            out += [f"    - {item}" for item in b["items"]]
        elif kind == "table":
            width = max((len(r) for r in b["rows"]), default=0)
            out.append(f"{head} table, {len(b['rows'])} rows x {width} columns:")
            out += ["    | " + " | ".join(row) for row in b["rows"]]
        elif kind == "equation":
            out.append(f"{head} equation: {b['latex']}")
        elif kind == "figure":
            out.append(f"{head} figure: {b['caption'] or '(no caption)'}")
        elif kind == "callout":
            title = f"{b['title']}: " if b["title"] else ""
            out.append(f"{head} {b['callout_kind']} box: {title}{b['text']}")
    return "\n".join(out)


def subject_name(subject) -> str:
    """The subject's name for the prompts, or an instruction to judge it from the notes."""
    return SUBJECT_NAMES.get(subject or "", "not given - judge it from the notes")


def plan_prompt(blocks, subject=None, max_examples=MAX_EXAMPLES) -> str:
    """The planner prompt. Raises ValueError for a note too long for one call."""
    notes = describe(blocks)
    if len(notes) > MAX_NOTE_CHARS:
        raise ValueError(f"the note is {len(notes):,} characters, over {MAX_NOTE_CHARS:,}")
    pages = len({b.get("page") for b in blocks}) or 1
    return PLAN_PROMPT.format(notes=notes, pages=pages, subject=subject_name(subject),
                              max_examples=max_examples)


def write_prompt(plan, index, blocks, subject=None) -> str:
    """The writer prompt for section `index` of `plan`."""
    sec = plan["sections"][index]
    outline = "\n".join(f"{i + 1}. {s['title']} - {s['goal']}" for i, s in enumerate(plan["sections"]))
    wanted = sorted({i for i in sec["covers"] + sec["examples"] if 0 <= i < len(blocks)})
    source = "\n".join(describe([blocks[i]]).replace("[0]", f"[{i}]", 1) for i in wanted)
    figs = [i for i in wanted if blocks[i]["type"] == "figure" and blocks[i].get("src")]
    figures = ""
    if figs:
        figures = ("\nTextbook figures (picture.kind = redraw, restyle or keep - see the rules):\n"
                   + "\n".join(f"[{i}] {blocks[i]['caption'] or '(no caption)'}" for i in figs) + "\n")
    return WRITE_PROMPT.format(outline=outline, title=sec["title"], goal=sec["goal"],
                               subject=subject_name(subject),
                               must="; ".join(sec["must_include"]) or "-",
                               n_examples=sec.get("worked_examples", 0),
                               pictures="; ".join(sec["pictures"]) or "-",
                               source=source or "(none)", figures=figures)


def _numbers(text: str) -> set:
    """The numbers in a text as rounded values, so 4.10 and 4.1 match."""
    return {round(float(n), 6) for n in NUMBER.findall(text or "")}


_DOUBLED = re.compile(r"\\\\(?=[()\[\]{}a-zA-Z])")   # two backslashes before ( or a command
# Words the planner puts around the real title ("Nota Ringkas dan Berfokus SPM: Karangan Umum
# Bahagian B" -> "Karangan Umum"). Label words go wherever they lead the title; a subject
# name only when a ":" or "-" follows it; an exam-paper part ("Bahagian B") at the end.
_LABEL = (r"nota|notes?|ringkas|ringkasan|berstruktur|lengkap|padat|ulang\s*kaji|kemas|spm|dan|"
          r"and|berfokus|focused|baharu|baru|new|study|revision|summary|structured|mantap|padu|"
          r"hebat|terbaik|pantas|power|super|kilat|cemerlang")
_SUBJECT = r"sejarah|matematik|bahasa\s+melayu|bahasa\s+inggeris|history|mathematics|english"
_NEW_TITLE = re.compile(rf"^\s*(?:(?:{_LABEL})\b[\s,]*)+(?:(?:{_SUBJECT})\b[\s,]*"
                        rf"(?:(?:{_LABEL})\b[\s,]*)*)?[:\-–]?\s*"
                        rf"|^\s*(?:{_SUBJECT})\s*[:\-–]\s*", re.I)
_PAPER_PART = re.compile(r"[\s,:\-–]*\(?\b(?:(?:bahagian|kertas|paper|section|part)\s+[A-Z0-9]{1,3}"
                         r"|spm)\)?\s*$", re.I)


def _undouble(value):
    r"""The writer's answer with doubled LaTeX backslashes made single, everywhere in it.

    The model sometimes writes \\( for \( (and \\frac for \frac), so maths shows as text.
    """
    if isinstance(value, str):
        return _DOUBLED.sub(r"\\", value)
    if isinstance(value, list):
        return [_undouble(v) for v in value]
    if isinstance(value, dict):
        return {k: _undouble(v) for k, v in value.items()}
    return value


def clean_title(title: str) -> str:
    """Just the topic: no "Nota Ringkas SPM:"-type label before it and no exam-paper part
    ("Bahagian B") after it. The title is kept as it was if nothing would be left."""
    title = (title or "").strip()
    clean = _NEW_TITLE.sub("", title)
    while _PAPER_PART.search(clean):              # "... Bahagian B SPM": both parts go
        clean = _PAPER_PART.sub("", clean)
    clean = clean.strip(" :-–")
    return clean or title


def to_blocks(answer, sec, page, source_blocks, source_numbers, label):
    """Page blocks for one written section, and review lines.

    Args:
        answer (dict): The writer's answer (WRITE_SCHEMA).
        sec (dict): The section's plan.
        page (int): Page given to the new blocks (for page markers and checks).
        source_blocks (list[dict]): All original blocks (original figures by number).
        source_numbers (set): Every number in the original, for the example check.
        label (str): Section label for review lines.
    """
    out = [new_block("heading", level=2, text=sec["title"], page=page)]
    review = []
    for raw in _undouble(answer.get("blocks") or []):
        kind = raw.get("type")
        if kind in ("paragraph", "list", "table", "equation", "callout"):
            block = new_block(kind, page=page, text=raw["text"], items=raw["items"],
                              ordered=raw["ordered"], rows=raw["rows"], header_row=raw["header_row"],
                              latex=raw["latex"], title=raw["title"],
                              callout_kind=raw["callout_kind"] if raw["callout_kind"] != "none" else "note")
            if kind in ("paragraph", "callout") and is_citation(block["text"]):
                review.append(f"{label}: a citation was left out ({block['text'][:60]!r})")
                continue
            if kind == "list":
                block["items"] = [i for i in block["items"] if not is_citation(i)]
                if not block["items"]:
                    continue
            if kind == "paragraph" and not block["text"].strip():
                continue
            out.append(block)
        elif kind == "heading":
            if raw["text"].strip():
                out.append(new_block("heading", level=min(max(raw["level"] or 3, 3), 4),
                                     text=raw["text"], page=page))
        elif kind == "example":
            if sum(b["type"] == "example" for b in out) >= sec.get("worked_examples", 0):
                review.append(f"{label}: example {raw['title']!r} left out - over the plan's "
                              f"{sec.get('worked_examples', 0)} for this section")
                continue
            block = new_block("example", page=page, title=raw["title"])
            block.update(question=raw["question"], steps=[s for s in raw["steps"] if s.strip()],
                         answer=raw["answer"])
            out.append(block)
            # the givens of the question: new ones mean a new example (working steps
            # naturally hold new numbers - the results of the calculation)
            new = _numbers(raw["question"]) - source_numbers
            if len(new) >= 2:
                shown = ", ".join(f"{v:g}" for v in sorted(new)[:6])
                review.append(f"{label}: example {raw['title']!r} is new (its numbers {shown} "
                              "are not in the PDF) - check its working")
        elif kind == "picture":
            block, why = _picture(raw["picture"], page, source_blocks)
            if block is None:
                review.append(f"{label}: picture {raw['picture']['caption']!r} not shown - {why}")
            else:
                if why:
                    review.append(f"{label}: picture {raw['picture']['caption']!r}: {why}")
                out.append(block)
    lists = [b for b in out if b["type"] == "list"]
    tables = [b for b in out if b["type"] == "table"]
    if any(_same_items(lb["items"], t["rows"]) for lb in lists for t in tables):
        review.append(f"{label}: the same items are both a list and a table - check one can go")
    if any(_same_table(a["rows"], b["rows"]) for i, a in enumerate(tables) for b in tables[i + 1:]):
        review.append(f"{label}: two tables list the same items - check one can go")
    return out, review


def _picture(pic, page, source_blocks):
    """A page block for one picture, or (None, why not)."""
    kind, caption = pic["kind"], pic["caption"]
    if kind == "graph":
        try:
            svg = render_graph(pic["graph"])
        except GraphError as e:
            return None, str(e)
        block = new_block("graph", page=page, caption=caption)
        block["svg"] = svg
        return block, ""
    if kind in ("timeline", "flow", "mindmap"):
        nodes = [n for n in pic["nodes"] if n["label"].strip() or n["detail"].strip()]
        if len(nodes) < 2:
            return None, "a diagram needs at least 2 nodes"
        block = new_block("diagram", page=page, title=caption)
        block.update(kind=kind, nodes=nodes, tag=False)
        return block, ""
    if kind in ("redraw", "restyle", "keep"):
        i = pic["figure_block"]
        if not (0 <= i < len(source_blocks) and source_blocks[i]["type"] == "figure"
                and source_blocks[i].get("src")):
            # the writer pointed at a block that is not a figure: draw its description as a
            # NEW illustration instead of losing the picture (the user's rule: notes have pictures)
            if not (pic["image_prompt"].strip() or caption.strip()):
                return None, f"block {i} is not a textbook figure and there is no description"
            rescued = dict(pic, kind="illustration",
                           image_prompt=pic["image_prompt"].strip() or caption.strip())
            block, why = _picture(rescued, page, source_blocks)
            note = f"block {i} is not a textbook figure - drawn as a new illustration"
            return block, (f"{note}; {why}" if why else note) if block else why
        source = source_blocks[i]
        said = " ".join((caption, pic["image_prompt"], source["caption"]))
        why = ""
        # code's safety net over the writer's choice (the user's rules)
        if kind != "keep" and EXACT_THING.search(said):
            why = f"{EXACT_THING.search(said).group(0)} - kept exactly as it is, not {kind}"
            kind = "keep"
        elif kind == "redraw" and (REAL_PERSON.search(said) or REAL_THING.search(said)):
            hit = (REAL_PERSON.search(said) or REAL_THING.search(said)).group(0).strip()
            why = f"real ({hit}...) - restyled (same picture, new art style), not redrawn"
            kind = "restyle"
        if kind == "keep":
            block = dict(source, page=page)
            if caption.strip():
                block["caption"] = caption
            return block, why
        block = new_block("illustration", page=page, title=caption or source["caption"])
        block.update(kind=kind, tag=False, reference=source["src"],
                     image_prompt=pic["image_prompt"].strip()
                     or f"The textbook figure: {source['caption'] or 'a figure'}")
        return block, why
    if kind == "illustration":
        if not pic["image_prompt"].strip():
            return None, "no description for the image model"
        named = REAL_PERSON.search(caption + " " + pic["image_prompt"])
        if named:
            return None, (f"a real person ({named.group(0).strip()}...) is never invented by the "
                          "image model - only restyled from a textbook photo")
        prompt, why = pic["image_prompt"].strip(), ""
        exact = EXACT_THING.search(caption + " " + prompt)
        if exact:
            # the image model gets flags, emblems and maps wrong: the picture is drawn without them
            prompt += NO_EXACT_THINGS
            why = f"{exact.group(0)} - drawn without flags, emblems, logos or maps (they must be exact)"
        block = new_block("illustration", page=page, title=caption)
        block.update(kind="illustration", image_prompt=prompt, tag=False)
        return block, why
    return None, f"unknown kind {kind!r}"


def make_note(blocks, plan_client, write_client, workers=6, force=False, log=print,
              subject=None, max_examples=MAX_EXAMPLES):
    """Plan and write the new note from the original blocks.

    Args:
        blocks (list[dict]): The original note's joined blocks (figures already cropped).
        plan_client, write_client: TextClients (caches _work/note_plan, _work/note_write).
        subject (str | None): The subject folder (theme name), told to both models.
        max_examples (int): Most worked examples in the whole note.

    Returns:
        tuple[str, list[dict], list[str]]: The new title, the new blocks, review lines.

    Raises:
        VisionError | ValueError: The plan could not be made (the caller reports it).
    """
    log("  pass 4: planning the new note")
    plan = plan_client.ask(plan_prompt(blocks, subject, max_examples), PLAN_SCHEMA, name="plan",
                           force=force)
    sections = [s for s in plan.get("sections") or [] if s["title"].strip()]
    if not sections:
        raise VisionError("the planner returned no sections")
    plan["sections"] = sections
    pages = len({b.get("page") for b in blocks})
    review = share_examples(sections, max_examples)
    if pages <= SHORT_PAGES and len(sections) > SHORT_MAX_SECTIONS:
        review.append(f"the plan has {len(sections)} sections for {pages} page(s) - the limit is "
                      f"{SHORT_MAX_SECTIONS}; check for sections that could be merged")
    log(f"  pass 5: writing {len(sections)} sections")

    def write(i):
        """Write section i: (answer, None), or (None, error) when the call failed."""
        try:
            return write_client.ask(write_prompt(plan, i, blocks, subject), WRITE_SCHEMA,
                                    name=f"s{i + 1:02d}", force=force), None
        except VisionError as e:
            return None, str(e)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        answers = list(pool.map(write, range(len(sections))))

    source_numbers = _numbers(describe(blocks))
    out, used = [], set()
    for i, (sec, (answer, err)) in enumerate(zip(sections, answers)):
        label = f"section {i + 1} {sec['title']!r}"
        wanted = [j for j in sec["covers"] + sec["examples"] if 0 <= j < len(blocks)]
        used.update(wanted)
        page = min((blocks[j].get("page") or 1 for j in wanted), default=1)
        if answer is None:
            review.append(f"{label}: not written - the call failed ({err[:100]})")
            continue
        new, lines = to_blocks(answer, sec, page, blocks, source_numbers, label)
        out += new
        review += lines

    unused = [b for j, b in enumerate(blocks)
              if j not in used and b["type"] in ("paragraph", "list", "table", "callout", "equation")
              and len(words(describe([b]))) >= 5 and not is_citation(describe([b]))]
    if unused:
        pages = sorted({b.get("page") for b in unused})
        review.append(f"{len(unused)} blocks of the PDF are in no section (pages "
                      f"{', '.join(map(str, pages))}) - check nothing but exercises or "
                      "repetition was left out")
    number_examples(out)
    return clean_title(plan.get("title")), out, review


def share_examples(sections, limit=MAX_EXAMPLES) -> list[str]:
    """Hold the plan to `limit` worked examples in the whole note, first sections first.

    Each section's `worked_examples` is set to what it may write; returns review lines.
    """
    left, cut = limit, []
    for sec in sections:
        want = max(0, int(sec.get("worked_examples") or 0))
        sec["worked_examples"] = min(want, left)
        left -= sec["worked_examples"]
        if want > sec["worked_examples"]:
            cut.append(sec["title"])
    if cut:
        return [f"the plan asked for more than {limit} worked examples - fewer written in: "
                + "; ".join(cut)]
    return []


_EXAMPLE_NO = re.compile(r"^\s*(contoh|example)\s*\d+\s*", re.I)


def number_examples(blocks):
    """Number worked examples 1, 2, 3... across the note (each section's writer starts at 1).

    "Contoh 3: Graf" keeps its word and its subtitle; a title without a number is left alone.
    """
    n = 0
    for b in blocks:
        if b["type"] != "example":
            continue
        m = _EXAMPLE_NO.match(b["title"] or "")
        if m:
            n += 1
            b["title"] = f"{m.group(1).capitalize()} {n}" + b["title"][m.end():].rstrip()
            if b["title"].endswith(" :"):
                b["title"] = b["title"][:-2]
