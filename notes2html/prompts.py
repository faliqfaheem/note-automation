"""Every prompt sent to a model, in one place.

Only the texts live here; the code that fills them in and the JSON schemas the answers
must follow stay with their modules (page_schema.py, notewriter.py, design.py, images.py).

Caches are keyed on the prompt text: changing a prompt re-asks everything that uses it
(costs tokens), so edit these on purpose.

    PAGE_PROMPT, TEXT_LAYER_NOTE   pass 2: read one PDF page (page_schema.page_prompt)
    PLAN_PROMPT                    pass 4: plan the new note (notewriter.plan_prompt)
    WRITE_PROMPT                   pass 5: write one section (notewriter.write_prompt)
    NO_EXACT_THINGS                added to an illustration prompt that names a flag, map ...
    STYLE, COVER, REDRAW_STYLE,    pass 6: the image model (images.ImageClient)
    RESTYLE_STYLE
    DESIGN_PROMPT                  pass 7: design the page's look (design.design_prompt)
"""

# --- pass 2: reading a page ---------------------------------------------------------------

PAGE_PROMPT = """\
You are converting one page of study notes into structured content for a web page.

The image shows the page. Red numbered boxes mark regions found by code; use
those numbers only to say which boxes make up a figure.

Return the page's content as blocks, in reading order:
- heading: a title. level 1 = chapter or main title, 2 = section, 3 = subsection, 4 = minor heading.
- paragraph: running text, one block per paragraph.
- list: bullet or numbered items, one string per item. ordered = true for numbered or lettered lists.
- table: rows of cell strings. header_row = true when the first row is a header.
- equation: displayed (stand-alone) maths as LaTeX in `latex`, without $ or \\[ \\] delimiters.
- figure: a diagram, chart, graph, photo or drawing. figure_ids = the numbers of the
  boxes that together cover it. caption = its printed caption or label, else "".
- callout: a boxed or highlighted note. callout_kind = definition, example, note, tip,
  warning or exercise. title = its printed title, else "". text = its body.

Rules:
- Transcribe exactly. Do not summarise, translate, correct or add anything; keep the page's language(s).
- In text, use **bold** and *italic* only where the page does, and \\( ... \\) for inline maths in LaTeX.
- Leave out page numbers, running headers and footers, and watermarks.
- A box that holds only text is not a figure: transcribe its text as blocks. Do not transcribe
  text that is part of a figure (axis labels, labels on a diagram).
- continues_previous_page = true only on a first block that finishes a sentence or paragraph
  begun on the previous page.
- Fields that do not apply to a block: "" for strings, [] for arrays, false for booleans,
  0 for level, "none" for callout_kind.
- If the page cannot be read at all, return no blocks and unreadable = true.
"""

# Appended to PAGE_PROMPT when the page has a text layer.
TEXT_LAYER_NOTE = """
The page's text layer follows. Use it for exact spelling and characters; the image
decides structure and reading order.
<<<
{text}
>>>"""

# --- pass 4: planning the new note (the user's note rules) --------------------------------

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

# --- pass 5: writing one section (the user's note rules) ----------------------------------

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

# --- pass 6: pictures from the image model ------------------------------------------------

# Added to a new illustration's prompt when it names a flag, emblem, logo or map: the image
# model gets these wrong, so the picture is drawn without them.
NO_EXACT_THINGS = (" Do not show any flag, national emblem, crest, coat of arms, logo or map "
                   "anywhere in the picture.")
# Added to every new illustration's prompt. No lettering: image models misspell words.
STYLE = ("\n\nStyle: a clear, friendly educational illustration for a school study note, "
         "plain light background. Do not draw any text, letters, numbers, labels, captions "
         "or signs anywhere in the picture.")
# The header picture, made when the note has no picture of its own.
COVER = ("A soft, calm, wide background illustration for the cover of a school study note "
         "about \"{title}\" ({subject}). Simple shapes and objects that suggest the topic, gentle "
         "colours, plenty of quiet space in the middle for a title, no close-up faces.")
# A textbook figure is never copied (the user's rule): it is only a reference for a new picture.
REDRAW_STYLE = ("\n\nThe attached picture is a textbook figure, given ONLY as a reference. Draw a NEW "
                "picture that shows the same thing - the same objects, amounts, arrangement and "
                "meaning, so it still matches the study note - but is clearly not a copy: change "
                "the colour scheme, the background and the drawing style, and change ordinary, "
                "unnamed people (gender, face, clothes, skin tone); a character the description "
                "names keeps who they are (age, gender). A clear, friendly educational "
                "illustration on a plain light background. Keep short labels that matter "
                "(letters, numbers, units) exactly as in "
                "the reference; add no other text, words, captions, logos or watermarks.")
# Real people, real events, documents, artefacts, real places: the same picture, another art style.
RESTYLE_STYLE = ("\n\nThe attached picture is a real historical photo or figure. Redraw THIS picture "
                 "in a different art style - a clean, friendly painted illustration for a school "
                 "study note. Keep everything that makes it true: every person stays exactly who "
                 "they are (same face, age, gender, clothes, pose and place in the picture), and "
                 "the scene, buildings, objects and their colours stay the same. Change ONLY the "
                 "drawing style. Add no text, captions, logos or watermarks.")

# --- pass 7: designing the page -----------------------------------------------------------

DESIGN_PROMPT = """\
You are a visual designer for school study notes. Design the look of ONE web page for
this note so that it suits the topic and helps students study. Be creative but
calm and readable: this is for learning, not advertising.

Note: {title}
Subject: {subject}
Sections:
{sections}

Choose from these menus:
- (the header is fixed: a picture behind the badge and title, tinted with header_bg - pick
  header_bg and header_text so the title reads clearly over a picture)
- sections: cards (each section a rounded card) | timeline (sections joined by a vertical
  line with numbered dots - good for history and sequences) | numbered (big section numbers
  in the margin) | tabs (a coloured title bar on each section) | plain (open page, headings
  and dividers)
- boxes (callouts and worked examples): rounded-soft | square-line | bold-edge
- density: airy (more space) | compact (tighter, for long notes)
- fonts: classic (Merriweather + Nunito) | technical (Outfit) | elegant (Playfair Display +
  Source Serif) | modern (Poppins + Inter) | friendly (Lora + Open Sans) | playful (Baloo 2
  + Nunito) | editorial (DM Serif Display + DM Sans) | clean (Manrope)
- colours, as #rrggbb: bg (page), card (section background), text, muted (secondary text),
  line (borders), accent, header_bg and header_text, and c1-c4 (four section colours that
  rotate: section numbers, labels, box edges). Text colours must be easy to read on bg and
  card; c1-c4 and accent are also used as text on card. Light or dark page, as suits the topic.
- section_layouts: one per section (section = its number above):
  standard (intro, content, callouts) | comparison (sub-parts side by side in columns) |
  profiles (a grid of cards, one per person or item) | process (numbered steps) |
  focus (one key idea or formula made prominent) | table-first (the table leads).
  Pick what fits each section's content; standard is fine.
- reason: one sentence on why this design suits the topic."""
