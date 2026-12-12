# note-automation

**Turns textbook PDFs into a new, well-structured revision note for Malaysian SPM
students - one self-contained HTML page per chapter.** An LLM reads each page, plans
the new note, writes it section by section and picks a visual design; plain Python
checks every answer, draws the graphs and diagrams, crops and redraws figures, and
builds the HTML. Nothing the model returns is trusted blindly: anything doubtful is
written to a review file for a human to check.

![A generated note: "5.2 Pembesaran" (Matematik Tingkatan 5)](docs/screenshot.png)

**Highlights**

- **7-pass pipeline** (read -> figures -> plan -> write -> pictures -> design -> HTML),
  with parallel API calls and an on-disk cache keyed on model + prompt + input, so a
  re-run costs nothing and a changed prompt re-asks only what it affects.
- **The model says *what*, code says *where*:** the vision model never outputs
  coordinates - code finds candidate boxes, numbers them on the page image, and the
  model only names the numbers that form a figure.
- **Structured output only:** every model answer follows a strict JSON schema; code
  builds every HTML tag, and colours chosen by the AI are corrected to WCAG AA contrast.
- **Safe maths:** graphs are evaluated from the writer's formulas through an
  arithmetic-only AST whitelist - no model output is ever executed.
- **Tested without the API:** 97 unit tests with sample PDFs and a fake model built in
  code; lint and tests run in CI.

Stack: Python 3.12, PyMuPDF, NumPy, OpenAI Responses + Images APIs (plain `requests`),
KaTeX.

## What the note contains

The new note has explanations, definitions, "Tip SPM" and "Kesilapan Lazim"
boxes, worked examples on the highest-yield ideas (3 by default, you choose the
maximum each run), and pictures: graphs drawn by code from formulas (exact),
timelines / flows / mind maps drawn by code, and pictures from the image model -
new ones, or redraws of a textbook figure. **Textbook pictures are not copied:** a
figure from the PDF is only sent to the image model as a reference for a new picture
(other colours, other style, other ordinary people - gender, face, clothes), so it
still matches the content. **Real material** - named people (Tun Mahathir, Tunku
Abdul Rahman...), real event photos, documents, artefacts, real buildings - is
**restyled**: the same picture, same people and scene, in another art style (if the
image model refuses, the original is shown). **Flags, emblems, logos and maps** are
kept exactly as they are. The AI adds a picture only where it helps the student.

## Setup (Windows, PowerShell, from this folder)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env        # then put your OPENAI_API_KEY in .env
```

## Run

Put each PDF in its subject folder under `input/`. The folder tells the AI the subject
(and gives the page its badge and language); the look is always designed by the AI:

```
input/
  sejarah/            Sejarah
  bahasa-melayu/      Bahasa Melayu
  bahasa-inggeris/    Bahasa Inggeris
  matematik/          Matematik
  notes.pdf           a PDF directly in input/ has no subject
```

```powershell
.venv\Scripts\python.exe pdf_to_html.py                          # every PDF in input/
.venv\Scripts\python.exe pdf_to_html.py sejarah                  # every PDF in input/sejarah/
.venv\Scripts\python.exe pdf_to_html.py "nota leftenan adnan.pdf"  # one PDF, found in its folder
.venv\Scripts\python.exe pdf_to_html.py notes.pdf --pages 1-5      # try a few pages first
.venv\Scripts\python.exe pdf_to_html.py sejarah --max-examples 4    # skip the question
```

Each run asks one question (Enter = 3):

```
Most worked examples in the whole note [3]:
```

`--max-examples N` (0-30) answers it in advance; with no terminal (a scheduled run)
it is 3. Every page gets the AI design and has no navigation bar. A PDF in a folder
that is not one of the four subjects is reported as FAILED (rename the folder, or
pass `--theme`).

| Option | Meaning |
|---|---|
| `--pages 1-3,7` | Use only these pages (1-based) |
| `--force` | Ask the model again even when an answer is cached |
| `--theme NAME` | Use this subject instead of the folder's (`default`, `sejarah`, `bahasa-melayu`, `bahasa-inggeris`, `matematik`) |
| `--model` | OpenAI text model (default `gpt-5.4`, or `NOTES_MODEL` in `.env`) |
| `--title` | Page title (default: the planner's title) |
| `--workers` | Pages and sections asked at the same time (default 6) |
| `--max-examples N` | Most worked examples in the whole note (default 3; asked when not given). A different number re-plans the note |
| `--image-model` | OpenAI image model (default `gpt-image-2`, or `NOTES_IMAGE_MODEL` in `.env`) |

Output, one folder per PDF, under its subject:

```
output/<subject>/<pdf-name>/
  index.html          the note in the AI design (open it in a browser)
  images/             ai_illustration1.png ... (new and redrawn pictures; no textbook crops)
  review.txt          what to check by hand (empty = nothing flagged)
  _work/pages/        cached page readings - re-runs are free
  _work/note_plan/    cached plan
  _work/note_write/   cached sections
  _work/images/       cached illustrations
  _work/design/       cached design answer
```

## How it works

| Pass | Work | Model calls |
|---|---|---|
| 1 load | Per page: read the text layer if there is one; find candidate boxes (embedded images and drawing clusters on a digital page, blocks of ink by XY-cut on a scan) | 0 |
| 2 read | Send the page image, with the boxes outlined and numbered, plus the text layer; the model returns JSON blocks in reading order. A failed page falls back to its text layer | 1 per page, cached |
| 3 figures | Crop each figure from the boxes the model named (on a digital page the crop shrinks to the diagram and its labels); drop running headers; check that 85% of each page's words were read; join the pages | 0 |
| 4 plan | The planner sees every block, numbered, and plans the new note: sections, goals, what each must include, which examples and pictures | 1, cached |
| 5 write | The writer writes each section as JSON blocks; code cleans them (maths, example numbering, citations, limits) | 1 per section, cached |
| 6 pictures | New pictures from the image model, and redraws: a textbook crop is sent as a reference (`/v1/images/edits`) for a new picture, then deleted. Graphs and diagrams are drawn by code | 1 per picture, cached |
| 7 html | The model designs the look (one small call); code builds `index.html` from it, in a staging folder swapped in only when complete; checks -> `review.txt` | 1, cached |

### The planner and the writer (`notes2html/notewriter.py`)

The user's rules are in the two prompts:

- **Fidelity:** official terms (kata kunci), definitions, dates, names and
  people's titles kept exactly; every INFO / Tahukah Anda? / Glosari / footnote
  kept; items grouped into logical categories; bibliographies left out.
- **Proportion:** 4-5 sections in total for 1-3 PDF pages; at most N worked
  examples in the whole note (N asked each run, default 3), on the highest-yield
  ideas and KBAT; no separate "how to answer SPM" section; a short KBAT part when
  the topic suits it. Both AIs are told the subject (from the input folder).
- **Pictures:** never a copy of a textbook figure - a redraw (the figure as a
  reference, changed colours / people / style, same meaning), a new illustration,
  or a code graph or diagram for anything exact.
- **One format:** a short intro, then the core facts in ONE format (a table OR a
  card grid OR a bullet list), then callouts. Tables only for comparisons,
  classifications or term-meaning pairs. Diagrams (timeline / flow / mind map) and pictures: as many as help - the AI
  decides, no limit.
- **Subject fit:** maths only for real formulas (never "Merdeka = A + B + C");
  timelines only for distinct events; worked examples show working and units in
  maths and science, Fakta + Huraian + Contoh in humanities and languages.
- Tip SPM and Kesilapan Lazim boxes; no exercises.

Code enforces what it safely can and reports the rest in `review.txt`:

| Rule | Code does |
|---|---|
| Worked-example limit (asked, default 3) | the plan's examples are shared out, first sections first; extra examples a section writes are left out |
| No bibliography | a block or list item with a URL, opening "Sumber:", or "diakses pada" is left out ("dicapai pada" alone is not: it also means "achieved on") |
| No copied figures | a redraw needs a real figure number; the crop is only the image model's reference and is deleted from `images/` |
| Real people and material | a title before a name (Tun, Tunku, Dato', Sultan, Presiden, Perdana Menteri, Mahatma...) or real-material words (dokumen, perjanjian, artifak, arkib, istana, masjid, monumen, perhimpunan...) turn a redraw into a restyle; a new illustration of a real person is left out (`REAL_PERSON`, `REAL_THING`) |
| Flags, emblems, maps | bendera / flag, jata, lambang, logo, emblem, mohor, peta / map: shown exactly as they are, never sent to the image model (`EXACT_THING`) |
| 4-5 sections for short notes | reported (merging sections is not safe in code) |
| One format | a list and a table, or two tables, with the same items are reported |
| New examples | an example whose numbers are not in the PDF is reported (check the working) |
| Nothing left out | source blocks no section used are reported |

Graphs (`graphs.py`) are evaluated from the writer's formula through an
arithmetic-only whitelist, so no code from the model ever runs.

### The AI design (`notes2html/design.py`)

One small call: the model reads the title, subject and section titles and picks a
look from fixed menus. It never writes CSS or HTML; code builds the page from the
choices, so the structure is always the same and nothing can break.

| Menu | Choices |
|---|---|
| header | fixed for every note: a picture behind the badge and title (the note's first new or redrawn picture; a note with none gets one cover picture made for its topic, `images/cover.png`); never a section list |
| sections | cards, timeline, numbered, tabs, plain |
| boxes | rounded-soft, square-line, bold-edge |
| density | airy, compact |
| fonts | classic, technical, elegant, modern, friendly, playful, editorial, clean (Google Fonts) |
| colours | free (#rrggbb): page, card, text, muted, lines, accent, header, 4 section colours |
| layout per section | standard, comparison, profiles, process, focus, table-first |

Code keeps only menu values (others fall back one by one), and every colour that
carries text is checked against its background (WCAG contrast 4.5) and darkened or
lightened until it passes. Layouts only group or move blocks within a section, never
drop them (`render.arrange`). Side-by-side cards are used only for short text: a
section whose groups hold a table, picture, diagram, example or long text stays full
width, and tip / warning boxes, diagrams and pictures always come after the cards. The design, its reason and any fixes are in `review.txt`.
The answer is cached, so a note keeps its look; `--force` asks for a new one. There is
no navigation bar (the user's choice). If the design call fails, a safe default design
is used.

### Figure crops (`notes2html/figures.py`)

A box the model names can be a whole region: a coloured activity panel, a banner,
a tip box, with the real diagram inside. On a page with a text layer, code tells
them apart: outlined drawings and photos with short labels ("A", "68°", "50 m")
are the diagram; filled panels, banners, frames and tables that carry sentences
are decoration. The crop shrinks to the diagram and its labels; a "figure" that is
only text in a frame is dropped. Every change is a line in `review.txt`.

### Automatic checks (`notes2html/checks.py`)

Free rules on the finished note; they only report: a heading that skips a level,
a heading with nothing under it, the same text twice, ragged table rows, and maths
KaTeX cannot draw.

### Project rules

- **The model says what, the pixels say where.** The model never gives
  coordinates; it picks numbered boxes that code found.
- **The model returns structure, not HTML.** Strict JSON schemas (content and
  design), then code builds every tag.
- **Exact things are code:** graphs, diagram text, numbering, crops.
- **Fail soft, report loudly.** Anything doubtful goes to `review.txt`.
- **Cache every answer**, keyed on model, prompt, schema and input. Changing a
  prompt re-asks only what uses it.

## Layout

```
pdf_to_html.py          command line
notes2html/
  pipeline.py           the pass sequence (convert)
  pdf_pages.py          text layer, word lists, --pages parsing
  candidates.py         candidate boxes, numbered page image, figure crops
  figures.py            tighten crops on digital pages: diagram + labels, no text
  config.py             defaults and limits (models, workers, worked examples, sizes)
  prompts.py            every prompt sent to a model, in one place
  page_schema.py        strict JSON schema a page is read into + the page prompt builder
  vision.py             OpenAI Responses calls: retries, cache, token usage
  blocks.py             answer checking, text-layer fallback, page joining
  notewriter.py         planner + writer schemas, and the code clean-up and limits
  graphs.py             graphs drawn by code from formulas (SVG)
  diagrams.py           timeline / flow / mind map and illustrations as HTML
  images.py             OpenAI image calls for illustrations, cached
  checks.py             free reader-facing rules -> review.txt
  render.py             blocks -> HTML: header, section cards, KaTeX (no navigation bar)
  design.py             the AI design: menus, contrast checks, CSS for each choice
  themes.py             subjects (name, badge, language, name given to the AI)
tests/                  unit tests, no API calls (sample PDFs and a fake AI built in code)
```

## Development

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -t .   # 97 tests, no API calls, ~2 s
.venv\Scripts\python.exe -m pip install ruff
.venv\Scripts\python.exe -m ruff check .                      # lint (rules in pyproject.toml)
```

CI (`.github/workflows/ci.yml`) runs both on every push and pull request.
Prompts are cached by their exact text: editing anything in `prompts.py` re-asks every
page or section that uses it on the next run (and costs tokens).

## Subjects

- To add a subject: add a `Theme(...)` line in `themes.py` (name, badge, language, and
  the name the AI is told) and the folder `input/<name>/`. The look needs nothing: the
  AI designs it.
- Fonts load from Google Fonts and KaTeX from a CDN, so they need internet.

## Known limits

- Rotated pages are not handled (boxes are drawn in unrotated coordinates).
- The note needs the API: there is no offline mode.
- The "one format" rule can still be broken when the writer shows items as
  subheadings with paragraphs and also as a table (seen in Sejarah section 5);
  code does not catch that shape yet.
