"""Illustrations from the OpenAI image model, cached so a re-run pays nothing.

The writer asks for these where they help (no limit: the AI decides). The prompt
forbids lettering because image models misspell words (worse in Malay).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
from pathlib import Path

from .vision import CACHE_VERSION, VisionError, post_form, post_json

IMAGE_URL = "https://api.openai.com/v1/images/generations"
EDIT_URL = "https://api.openai.com/v1/images/edits"
DEFAULT_IMAGE_MODEL = "gpt-image-2"   # gpt-image-1 is not on this account (checked 2026-11-23)
STYLE = ("\n\nStyle: a clear, friendly educational illustration for a school study note, "
         "plain light background. Do not draw any text, letters, numbers, labels, captions "
         "or signs anywhere in the picture.")
COVER = ("A soft, calm, wide background illustration for the cover of a school study note "
         "about \"{title}\" ({subject}). Simple shapes and objects that suggest the topic, gentle "
         "colours, plenty of quiet space in the middle for a title, no close-up faces.")
# A textbook figure is never copied (the user's rule): it is only a reference for a new picture.
REDRAW_STYLE = ("\n\nThe attached picture is a textbook figure, given ONLY as a reference. Draw a NEW "
                "picture that shows the same thing - the same objects, amounts, arrangement and "
                "meaning, so it still matches the study note - but is clearly not a copy: change "
                "the colour scheme, the background and the drawing style, and change ordinary, "
                "unnamed people (gender, face, clothes, skin tone); a character the description "
                "names keeps who they are (age, gender). A clear, friendly educational illustration on a plain light "
                "background. Keep short labels that matter (letters, numbers, units) exactly as in "
                "the reference; add no other text, words, captions, logos or watermarks.")
# Real people, real events, documents, artefacts, real places: the same picture, another art style.
RESTYLE_STYLE = ("\n\nThe attached picture is a real historical photo or figure. Redraw THIS picture "
                 "in a different art style - a clean, friendly painted illustration for a school "
                 "study note. Keep everything that makes it true: every person stays exactly who "
                 "they are (same face, age, gender, clothes, pose and place in the picture), and "
                 "the scene, buildings, objects and their colours stay the same. Change ONLY the "
                 "drawing style. Add no text, captions, logos or watermarks.")


class ImageClient:
    """Makes one PNG per prompt.

    Args:
        model (str): OpenAI image model.
        cache_dir (Path | None): Where pictures are cached; None disables the cache.
        api_key (str | None): Defaults to $OPENAI_API_KEY.
        size (str): Picture size, e.g. "1536x1024" (landscape).
        quality (str): "low", "medium" or "high" (price rises with it).
    """

    def __init__(self, model=DEFAULT_IMAGE_MODEL, cache_dir=None, api_key=None,
                 size="1536x1024", quality="medium", timeout=300, max_retries=3):
        """Set up the client; nothing is sent until a picture is asked for."""
        self.model, self.size, self.quality = model, size, quality
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.timeout, self.max_retries = timeout, max_retries
        self.usage = {"images": 0, "images_cached": 0}
        self._lock = threading.Lock()

    def generate(self, prompt: str, force=False) -> bytes:
        """The PNG for `prompt` (the no-text style is added here).

        Raises:
            VisionError: No API key, a refused prompt, or the call failed.
        """
        full = prompt.strip() + STYLE
        key = hashlib.sha256(json.dumps([CACHE_VERSION, self.model, full, self.size,
                                         self.quality]).encode("utf-8")).hexdigest()
        path = self.cache_dir / f"{key[:20]}.png" if self.cache_dir else None
        if path and path.exists() and not force:
            with self._lock:
                self.usage["images_cached"] += 1
            return path.read_bytes()
        if not self.api_key:
            raise VisionError("OPENAI_API_KEY is not set (add it to .env)")
        body = {"model": self.model, "prompt": full, "size": self.size,
                "quality": self.quality, "n": 1}
        data = post_json(IMAGE_URL, body, self.api_key, self.timeout, self.max_retries)
        try:
            png = base64.b64decode(data["data"][0]["b64_json"])
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise VisionError(f"image answer has no picture ({type(e).__name__})") from e
        with self._lock:
            self.usage["images"] += 1
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(png)
        return png

    def redraw(self, prompt: str, reference: bytes, force=False) -> bytes:
        """A NEW picture made from a textbook figure (`reference`, PNG bytes) - same meaning,
        other colours, people and style (REDRAW_STYLE is added here).

        Raises:
            VisionError: No API key, a refused prompt, or the call failed.
        """
        return self._from_reference(prompt.strip() + REDRAW_STYLE, reference, force)

    def restyle(self, prompt: str, reference: bytes, force=False) -> bytes:
        """The same picture - same people, scene and colours - in another art style
        (RESTYLE_STYLE is added here). For real people and historical photos.

        Raises:
            VisionError: No API key, a refused prompt, or the call failed.
        """
        return self._from_reference(prompt.strip() + RESTYLE_STYLE, reference, force)

    def _from_reference(self, full: str, reference: bytes, force: bool) -> bytes:
        """The PNG made from `reference` and the full prompt by the edits endpoint (cached like generate)."""
        key = hashlib.sha256(json.dumps([CACHE_VERSION, self.model, full, self.size, self.quality,
                                         hashlib.sha256(reference).hexdigest()]).encode("utf-8")
                             ).hexdigest()
        path = self.cache_dir / f"r_{key[:20]}.png" if self.cache_dir else None
        if path and path.exists() and not force:
            with self._lock:
                self.usage["images_cached"] += 1
            return path.read_bytes()
        if not self.api_key:
            raise VisionError("OPENAI_API_KEY is not set (add it to .env)")
        data = {"model": self.model, "prompt": full, "size": self.size, "quality": self.quality,
                "n": "1"}
        reply = post_form(EDIT_URL, data, {"image": ("reference.png", reference, "image/png")},
                          self.api_key, self.timeout, self.max_retries)
        try:
            png = base64.b64decode(reply["data"][0]["b64_json"])
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise VisionError(f"image answer has no picture ({type(e).__name__})") from e
        with self._lock:
            self.usage["images"] += 1
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(png)
        return png
