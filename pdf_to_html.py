#!/usr/bin/env python3
"""Write a new, better study note (one HTML page) from PDF study notes.

    python pdf_to_html.py                          every PDF in input/ and its subject folders
    python pdf_to_html.py sejarah                  every PDF in input/sejarah/
    python pdf_to_html.py NOTES.pdf [--pages 1-5] [--force] [--max-examples 4]

The model reads the PDF, a planner designs the new note's structure, and a writer
writes each section at SPM level with worked examples. Pictures are added where they
help: graphs and diagrams drawn by code, new illustrations by the image model,
textbook figures redrawn or restyled; flags, emblems and maps kept exactly. The model
also designs the page's look for the topic (fixed menus, colours checked for
readability); code builds the HTML. Each run asks the most worked examples for the
whole note (Enter = 3); --max-examples N skips the question.

The subject folder a PDF sits in tells the AI the subject: input/sejarah/,
input/bahasa-melayu/, input/bahasa-inggeris/, input/matematik/. A PDF directly in
input/ has no subject. A bare file name is looked up in input/ and its subject folders.
Output goes to output/<subject>/<pdf-name>/index.html, with images/ and
review.txt beside it.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from notes2html.config import DEFAULT_IMAGE_MODEL, DEFAULT_MODEL, MAX_EXAMPLES, MAX_EXAMPLES_LIMIT, WORKERS
from notes2html.pipeline import convert
from notes2html.themes import DEFAULT, THEMES

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "input"


def _pdfs_in(folder: Path) -> list[Path]:
    """The PDFs directly in `folder`, sorted by name."""
    return sorted(p for p in folder.iterdir() if p.suffix.lower() == ".pdf")


def resolve(arg: str) -> list[Path]:
    """The PDF(s) an argument names: a file, a folder, or a name inside input/."""
    for path in (Path(arg), INPUT / arg):
        if path.is_file():
            return [path]
        if path.is_dir():
            found = _pdfs_in(path)
            if not found:
                raise SystemExit(f"no PDFs in {path}")
            return found
    hits = sorted(INPUT.glob(f"*/{arg}"))
    if len(hits) == 1:
        return hits
    if len(hits) > 1:
        raise SystemExit(f"{arg} is in more than one subject folder: "
                         + ", ".join(str(h.parent.name) for h in hits) + " - give the folder too")
    raise SystemExit(f"PDF not found: {arg} (also looked in {INPUT} and its subject folders)")


def all_inputs() -> list[Path]:
    """Every PDF in input/ and in its subject folders."""
    pdfs = _pdfs_in(INPUT)
    for folder in sorted(p for p in INPUT.iterdir() if p.is_dir()):
        pdfs += _pdfs_in(folder)
    return pdfs


def subject_of(pdf: Path) -> str | None:
    """The theme from the PDF's folder: None for input/ itself or a folder outside input/.

    Raises:
        ValueError: The PDF is in a folder under input/ that is not a known subject.
    """
    folder = pdf.resolve().parent
    if folder == INPUT.resolve():
        return None
    if folder.name in THEMES:
        return folder.name
    if folder.parent == INPUT.resolve():
        raise ValueError(f"input/{folder.name}/ is not a subject folder - rename it to one of: "
                         + ", ".join(t for t in THEMES if t != DEFAULT) + " (or use --theme)")
    return None


def ask_max_examples(read=input, interactive=None, default=MAX_EXAMPLES) -> int:
    """Ask the most worked examples for the whole note. Without a terminal it is `default`."""
    if interactive is None:
        interactive = sys.stdin is not None and sys.stdin.isatty()
    if not interactive:
        return default
    while True:
        try:
            answer = read(f"Most worked examples in the whole note [{default}]: ").strip()
        except EOFError:
            return default
        if not answer:
            return default
        if answer.isdigit() and int(answer) <= MAX_EXAMPLES_LIMIT:
            return int(answer)
        print(f"  please type a number from 0 to {MAX_EXAMPLES_LIMIT}")


def main(argv=None) -> int:
    """Command line entry point. Returns the process exit code."""
    load_dotenv(ROOT / ".env")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")   # Windows consoles without UTF-8
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="*",
                    help="PDF files or subject folders (default: everything in input/)")
    ap.add_argument("--out", default=str(ROOT / "output"), help="output folder (default output/)")
    ap.add_argument("--pages", help='pages to convert, e.g. "1-3,7" (default all)')
    ap.add_argument("--model", default=os.environ.get("NOTES_MODEL", DEFAULT_MODEL),
                    help=f"OpenAI text model (default {DEFAULT_MODEL}, or NOTES_MODEL in .env)")
    ap.add_argument("--title", help="page title (default: the planner's title)")
    ap.add_argument("--theme", choices=sorted(THEMES),
                    help="subject (default: from the PDF's folder): badge, language, and what the AI is told")
    ap.add_argument("--force", action="store_true", help="ignore cached model answers")
    ap.add_argument("--workers", type=int, default=WORKERS,
                    help=f"pages and sections asked at the same time (default {WORKERS})")
    ap.add_argument("--image-model", default=os.environ.get("NOTES_IMAGE_MODEL", DEFAULT_IMAGE_MODEL),
                    help=f"OpenAI image model (default {DEFAULT_IMAGE_MODEL}, or NOTES_IMAGE_MODEL)")
    ap.add_argument("--max-examples", type=int,
                    help=f"most worked examples in the whole note, 0-{MAX_EXAMPLES_LIMIT} "
                         f"(default {MAX_EXAMPLES}; not given: asked at the start)")
    args = ap.parse_args(argv)

    pdfs = [p for arg in args.pdf for p in resolve(arg)] if args.pdf else all_inputs()
    if not pdfs:
        raise SystemExit(f"no PDFs in {INPUT} - put them in a subject folder there")
    if args.max_examples is None:
        args.max_examples = ask_max_examples()
    if not 0 <= args.max_examples <= MAX_EXAMPLES_LIMIT:
        ap.error(f"--max-examples must be from 0 to {MAX_EXAMPLES_LIMIT}")

    status = 0
    for pdf in pdfs:
        try:
            subject = args.theme or subject_of(pdf)
            out_root = Path(args.out)
            if subject and subject != DEFAULT:
                out_root /= subject
            print(f"[{subject or DEFAULT}]")
            result = convert(pdf, out_root, model=args.model, pages=args.pages,
                             force=args.force, workers=args.workers,
                             title=args.title, theme=subject,
                             image_model=args.image_model,
                             max_examples=args.max_examples)
        except (RuntimeError, ValueError) as e:
            print(f"  {pdf.name} FAILED: {e}")
            status = 1
            continue
        u = result.usage
        print(f"  model: {u['calls']} calls, {u['cached']} cached, "
              f"{u['input_tokens']:,} in / {u['output_tokens']:,} out tokens")
        if u.get("images") or u.get("images_cached"):
            print(f"  images: {u['images']} made, {u['images_cached']} cached")
        print(f"  review: {len(result.review)} lines")
        for line in result.review[:10]:
            print(f"    - {line}")
        if len(result.review) > 10:
            print(f"    ... see {result.out_dir / 'review.txt'}")
        print(f"  -> {result.html_path}")
    return status


if __name__ == "__main__":
    sys.exit(main())
