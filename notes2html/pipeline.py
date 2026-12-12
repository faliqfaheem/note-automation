"""PDF notes to a NEW study note in HTML: the pass sequence.

1 load      per page: text layer (if any) and candidate boxes
2 read      one cached vision call per page -> JSON blocks (a failed page: text layer)
3 figures   crop each figure from the boxes the model named; on a digital page the crop
            shrinks to the diagram and its labels, leaving text out (figures.py);
            running headers dropped, text coverage checked, pages joined
4 plan      the planner designs the new note (notewriter.py)
5 write     the writer writes each section (notewriter.py)
6 pictures  illustrations from the image model (images.py); graphs and diagrams are
            drawn by code when the page is rendered
7 html      the model designs the look (design.py, one small call); code builds
            index.html (render.py) in a staging folder; checks.py rules and everything
            doubtful -> review.txt
"""

from __future__ import annotations

import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz

from . import candidates as cand
from . import design as designs
from . import figures, notewriter
from .blocks import block_text, check_page, join_pages, new_block, text_layer_blocks
from .checks import check_duplicates, check_empty_sections, check_heading_levels, check_latex, check_tables
from .config import DEFAULT_IMAGE_MODEL, DEFAULT_MODEL, MAX_EXAMPLES, WORKERS
from .images import ImageClient
from .page_schema import PAGE_SCHEMA, page_prompt
from .pdf_pages import line_key, parse_pages, read_text, running_lines, words
from .prompts import COVER
from .render import header_picture, render_document
from .themes import get_theme
from .vision import TextClient, VisionClient, VisionError

COVERAGE_MIN = 0.85   # share of a page's text-layer words that must reach the HTML
RUNNING_HEADING_CHARS = 15   # a heading this long that repeats in the margin is a running header
# index-ai.html and compare.html are no longer made; listed so a run removes old ones
OUTPUTS = ("index.html", "index-ai.html", "compare.html", "images", "review.txt")


@dataclass
class Result:
    """What a conversion produced."""
    out_dir: Path
    html_path: Path
    pages: int
    figures: int
    review: list[str] = field(default_factory=list)
    usage: dict = field(default_factory=dict)


def slugify(name: str) -> str:
    """A folder-safe name: letters, digits and single hyphens."""
    return re.sub(r"[^\w]+", "-", name, flags=re.UNICODE).strip("-").lower() or "notes"


def _page_job(doc, pno):
    """What pass 2 needs for one page: its text layer, candidate boxes and numbered page image."""
    page = doc[pno]
    text = read_text(page)
    boxes = cand.digital_candidates(page) if text.has_text else cand.scanned_candidates(page)
    image = cand.annotated_page(doc, pno, boxes)
    return {"pno": pno, "page_no": pno + 1, "text": text, "boxes": boxes, "image": image}


def _read_pages(doc, selected, client, workers, force, log):
    """Passes 1 and 2: load the selected pages and read each with the model.

    Returns:
        tuple[list[dict], list[list[dict]], list[str]]: The page jobs, each page's
        blocks, and review lines.

    Raises:
        RuntimeError: Every page's model call failed.
    """
    jobs = [_page_job(doc, pno) for pno in selected]
    scanned = sum(not j["text"].has_text for j in jobs)
    log(f"  pass 1: {len(jobs) - scanned} pages with a text layer, {scanned} scanned")
    log(f"  pass 2: reading {len(jobs)} pages with {client.model} ({workers} at a time)")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        answers = list(pool.map(lambda j: _read_page(client, j, force), jobs))
    if jobs and not any(ok for _, _, ok in answers):
        raise RuntimeError("every page's model call failed - see the first reason: "
                           + answers[0][1][0])
    page_blocks, review = [], []
    for blocks, issues, _ok in answers:
        page_blocks.append(blocks)
        review += issues
    return jobs, page_blocks, review


def _fallback_blocks(job):
    """Text-layer blocks with the page's embedded images slotted in by position."""
    blocks = text_layer_blocks(job["text"].lines, job["page_no"])
    for box in job["boxes"]:
        blocks.append(new_block("figure", page=job["page_no"], _y=box.y0, _rect=box))
    return sorted(blocks, key=lambda b: b.get("_y", 0))


def _read_page(client, job, force):
    """One page's blocks and review lines from the model, or the text layer if it fails."""
    page_no = job["page_no"]
    try:
        result = client.ask(page_prompt(job["text"].text), PAGE_SCHEMA, job["image"],
                            name=f"p{page_no:03d}", force=force)
    except VisionError as e:
        fallback = _fallback_blocks(job) if job["text"].has_text else []
        how = "used the text layer" if fallback else "page left out (scanned, no text layer)"
        return fallback, [f"page {page_no}: model call failed ({str(e)[:120]}); {how}"], False
    blocks, issues = check_page(result, page_no, len(job["boxes"]))
    return blocks, issues, True


def _crop_figures(doc, jobs, page_blocks, images_dir):
    """Crop every figure; on a digital page figures.refine() keeps text out of the picture.

    Returns:
        tuple[int, list[str]]: Figures written, and review lines. A figure that was
        only text in a frame is removed from its page's blocks.
    """
    count, review = 0, []
    for p, (job, blocks) in enumerate(zip(jobs, page_blocks, strict=True)):
        page = doc[job["pno"]]
        shapes = page_words = None
        if job["text"].has_text:
            shapes = figures.PageShapes(page, job["text"].lines)
            page_words = set(words(" ".join(block_text(b) for b in blocks
                                            if b["type"] != "figure")))
        n, dropped = 0, set()
        for block in blocks:
            if block["type"] != "figure":
                continue
            rect = block.get("_rect")
            if rect is None:
                rect = fitz.Rect(job["boxes"][block["figure_ids"][0] - 1])
                for i in block["figure_ids"][1:]:
                    rect.include_rect(job["boxes"][i - 1])
            n += 1
            name = f"p{job['page_no']:03d}_fig{n}.png"
            hide = []
            if shapes is not None:
                refined = figures.refine(shapes, rect, page_words, name)
                if refined.note:
                    review.append(f"page {job['page_no']}: {refined.note}")
                if refined.rect is None:
                    dropped.add(id(block))
                    continue
                rect, hide = refined.rect, refined.hide
            cand.crop(page, rect, images_dir / name, hide=hide)
            block["src"] = f"images/{name}"
            block["_frac"] = rect.get_area() / max(page.rect.get_area(), 1)   # for checks.py
            count += 1
        if dropped:
            page_blocks[p] = [b for b in blocks if id(b) not in dropped]
    return count, review


def _drop_running_lines(page_blocks, running):
    """Remove text blocks that only repeat a running header or footer.

    The model is told to leave these out but does not always; a block whose
    every line is a running line is dropped. A heading counts only when it is a
    long line (a book or chapter title on every page): a short heading such as
    "Solution:" can sit near the top of two pages and still be real content.
    Returns review lines.
    """
    dropped = []
    for i, blocks in enumerate(page_blocks):
        kept = []
        for block in blocks:
            kind = block["type"]
            text = block.get("text", "") if kind in ("paragraph", "callout", "heading") else ""
            keys = [line_key(t) for t in text.splitlines() if line_key(t)]
            if kind == "heading" and sum(map(len, keys)) < RUNNING_HEADING_CHARS:
                keys = []
            if keys and all(k in running for k in keys):
                dropped.append(f"page {block.get('page')}")
                continue
            kept.append(block)
        page_blocks[i] = kept
    if not dropped:
        return []
    return [f"left out a running header/footer the model kept ({', '.join(dropped)}) - "
            "it repeats on every page; check if it was real content"]


def _coverage_issues(jobs, page_blocks, running=frozenset()):
    """Review lines for pages where the model's reading has under COVERAGE_MIN of the
    text-layer words (running headers and footers not counted)."""
    issues = []
    for job, blocks in zip(jobs, page_blocks, strict=True):
        source = set(words(" ".join(line["text"] for line in job["text"].lines
                                    if line_key(line["text"]) not in running)))
        if not job["text"].has_text or len(source) < 15:
            continue
        got = set(words(" ".join(block_text(b) for b in blocks)))
        share = len(source & got) / len(source)
        if share < COVERAGE_MIN:
            missing = sorted(source - got)[:8]
            issues.append(f"page {job['page_no']}: only {share:.0%} of the text layer's words are "
                          f"in the HTML (missing e.g. {', '.join(missing)}) - check for dropped text "
                          "(labels inside figures are expected to be missing)")
    return issues


def _promote(staging: Path, out_dir: Path):
    """Replace the previous outputs with the staged ones; _work/ (the cache) is kept."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in OUTPUTS:
        old = out_dir / name
        if old.is_dir():
            shutil.rmtree(old)
        elif old.exists():
            old.unlink()
        if (staging / name).exists():
            shutil.move(str(staging / name), str(old))
    shutil.rmtree(staging, ignore_errors=True)


def _illustrate(blocks, image_model, work, images_dir, force, log):
    """Make the writer's pictures: new illustrations, and redraws of textbook figures
    (the crop is only the image model's reference, never shown). Returns (blocks, review, client)."""
    wanted = [b for b in blocks if b["type"] == "illustration"]
    client = ImageClient(image_model, cache_dir=work / "images")
    review = []
    if wanted:
        kinds = [b.get("kind") for b in wanted]
        log(f"  pass 6: drawing {len(wanted)} picture(s) with {image_model} "
            f"({kinds.count('redraw')} redrawn, {kinds.count('restyle')} restyled)")
    for n, block in enumerate(wanted, 1):
        ref = images_dir / Path(block["reference"]).name if block.get("reference") else None
        try:
            if ref is not None and not ref.exists():
                raise VisionError(f"reference {ref.name} is missing")
            if block.get("kind") == "redraw":
                png = client.redraw(block["image_prompt"], ref.read_bytes(), force=force)
            elif block.get("kind") == "restyle":
                png = client.restyle(block["image_prompt"], ref.read_bytes(), force=force)
            else:
                png = client.generate(block["image_prompt"], force=force)
        except VisionError as e:
            if block.get("kind") == "restyle" and ref is not None and ref.exists():
                # real material the image model would not redo: the note still gets the picture
                block.clear()
                block.update(new_block("figure", page=block.get("page"), src=f"images/{ref.name}",
                                       caption=""))
                review.append(f"restyle of {ref.name} not made ({str(e)[:100]}) - the original "
                              "picture is shown")
                continue
            review.append(f"AI picture {block['title']!r} not made ({str(e)[:120]}) - left out")
            continue
        name = f"ai_illustration{n}.png"
        (images_dir / name).write_bytes(png)
        block["src"] = f"images/{name}"
    return [b for b in blocks if b["type"] != "illustration" or b.get("src")], review, client


def _cover(blocks, title, subject, client, images_dir, force, log):
    """The header picture: the note's own, or one made for the topic when it has none.
    Returns (src | None, review lines)."""
    if header_picture(blocks):
        return None, []
    log("  pass 6: drawing the header picture")
    try:
        png = client.generate(COVER.format(title=title, subject=subject or "study note"), force=force)
    except VisionError as e:
        return None, [f"header picture not made ({str(e)[:120]}) - plain header"]
    (images_dir / "cover.png").write_bytes(png)
    return "images/cover.png", []


def _write_note(blocks, title, model, work, workers, force, log, subject=None,
                max_examples=MAX_EXAMPLES):
    """Plan and write the new note. Returns (title, blocks, review, usages).

    Raises:
        RuntimeError: The plan could not be made - nothing to build the page from.
    """
    plan_client = TextClient(model, cache_dir=work / "note_plan")
    write_client = TextClient(model, cache_dir=work / "note_write")
    try:
        new_title, new_blocks, review = notewriter.make_note(blocks, plan_client, write_client,
                                                             workers, force, log, subject,
                                                             max_examples)
    except (ValueError, VisionError) as e:
        raise RuntimeError(f"the new note could not be planned: {str(e)[:200]}") from e
    if not new_blocks:
        raise RuntimeError("no section of the new note could be written - see review lines")
    return title or new_title or "Nota", new_blocks, review, [plan_client.usage, write_client.usage]


def _design(title, blocks, subject, model, work, force, log):
    """Pass 7: ask the model for the page design and check it. Returns (Design | None, review, usage)."""
    client = TextClient(model, cache_dir=work / "design")
    sections = [b["text"] for b in blocks if b["type"] == "heading" and b["level"] == 2]
    log(f"  pass 7: {model} designing the page")
    try:
        raw = client.ask(designs.design_prompt(title, notewriter.subject_name(subject), sections),
                         designs.DESIGN_SCHEMA, name="design", force=force)
    except VisionError as e:
        return None, [f"design: the call failed ({str(e)[:120]}) - the default design is used"], \
            client.usage
    design, review = designs.check_design(raw, len(sections))
    review.insert(0, f"design (AI): {design.header} header, {design.sections} sections, "
                     f"{design.fonts} fonts - {design.reason}")
    return design, review, client.usage


def _remove_unused_images(blocks, images_dir):
    """Delete what the page does not show - every textbook crop (they were only references) -
    so images/ holds only the new pictures."""
    used = {Path(b["src"]).name for b in blocks if b.get("src")}
    for f in images_dir.glob("*.png"):
        if f.name not in used:
            f.unlink()


def _total_usage(*usages) -> dict:
    """Several usage counts (calls, tokens, images) added up."""
    total = {"calls": 0, "cached": 0, "input_tokens": 0, "output_tokens": 0,
             "images": 0, "images_cached": 0}
    for usage in usages:
        for k, v in usage.items():
            total[k] = total.get(k, 0) + v
    return total


def convert(pdf_path, out_root, *, model=DEFAULT_MODEL, pages=None, force=False,
            workers=WORKERS, title=None, theme=None,
            image_model=DEFAULT_IMAGE_MODEL, max_examples=MAX_EXAMPLES,
            log=print) -> Result:
    """Write a new study note from one PDF: <out_root>/<name>/index.html with its pictures.

    Args:
        pdf_path (str | Path): The notes PDF.
        out_root (str | Path): Folder that receives one sub-folder per PDF.
        model (str): OpenAI model for reading, planning, writing and the page design.
        pages (str | None): Page selection like "1-3,5"; None for all.
        force (bool): Ask the model again even when an answer is cached.
        workers (int): Pages read (and sections written) at the same time.
        title (str | None): Page title; defaults to the planner's title.
        theme (str | None): Subject (themes.py); None when the PDF has none.
        image_model (str): OpenAI image model for illustrations.
        max_examples (int): Most worked examples in the whole note.
        log (callable): Progress output.

    Returns:
        Result: Output paths, counts, review lines and token usage.

    Raises:
        ValueError: Unknown subject or a bad page selection.
        RuntimeError: Every page's model call failed, or the note could not be planned
            or written, so nothing usable was produced.
    """
    pdf_path, out_root = Path(pdf_path), Path(out_root)
    theme = get_theme(theme)            # fail before any model call
    name = slugify(pdf_path.stem)
    out_dir = out_root / name
    work = out_dir / "_work"
    with fitz.open(pdf_path) as doc:
        selected = parse_pages(pages, doc.page_count)
        log(f"  {pdf_path.name}: {len(selected)} of {doc.page_count} pages")
        client = VisionClient(model, cache_dir=work / "pages")
        jobs, page_blocks, review = _read_pages(doc, selected, client, workers, force, log)
        usages = [client.usage]

        staging = out_root / f".staging-{name}"
        shutil.rmtree(staging, ignore_errors=True)
        images = staging / "images"
        images.mkdir(parents=True)
        try:
            n_figures, lines = _crop_figures(doc, jobs, page_blocks, images)
            review += lines
            log(f"  pass 3: {n_figures} figures cropped")
            running = running_lines([j["text"] for j in jobs])
            review += _drop_running_lines(page_blocks, running)
            review += _coverage_issues(jobs, page_blocks, running)
            blocks = join_pages(page_blocks)

            title, blocks, lines, more = _write_note(blocks, title, model, work, workers, force,
                                                     log, theme.name, max(0, int(max_examples)))
            review += lines
            usages += more

            blocks, lines, image_client = _illustrate(blocks, image_model, work, images, force, log)
            review += lines
            cover, lines = _cover(blocks, title, theme.prompt_name, image_client, images, force, log)
            review += lines
            usages.append(image_client.usage)
            _remove_unused_images(blocks + ([{"src": cover}] if cover else []), images)

            for check in (check_heading_levels, check_empty_sections, check_tables, check_latex,
                          check_duplicates):
                review += check(blocks)
            look, lines, usage = _design(title, blocks, theme.name, model, work, force, log)
            review += lines
            usages.append(usage)
            (staging / "index.html").write_text(render_document(title, blocks, theme, design=look,
                                                                cover=cover), encoding="utf-8")
            (staging / "review.txt").write_text("\n".join(review) + ("\n" if review else ""),
                                                encoding="utf-8")
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)   # a failed run leaves the old output alone
            raise
    _promote(staging, out_dir)
    return Result(out_dir, out_dir / "index.html", len(jobs), n_figures, review,
                  _total_usage(*usages))
