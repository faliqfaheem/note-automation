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

from .config import DEFAULT_IMAGE_MODEL
from .prompts import REDRAW_STYLE, RESTYLE_STYLE, STYLE
from .vision import CACHE_VERSION, VisionError, post_form, post_json

IMAGE_URL = "https://api.openai.com/v1/images/generations"
EDIT_URL = "https://api.openai.com/v1/images/edits"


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
        """The PNG for `prompt` (the no-text STYLE is added here).

        Raises:
            VisionError: No API key, a refused prompt, or the call failed.
        """
        full = prompt.strip() + STYLE
        body = {"model": self.model, "prompt": full, "size": self.size,
                "quality": self.quality, "n": 1}
        return self._cached([full], "", lambda: post_json(
            IMAGE_URL, body, self.api_key, self.timeout, self.max_retries), force)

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
        """The PNG the edits endpoint makes from `reference` and the full prompt."""
        data = {"model": self.model, "prompt": full, "size": self.size, "quality": self.quality,
                "n": "1"}
        files = {"image": ("reference.png", reference, "image/png")}
        return self._cached([full, hashlib.sha256(reference).hexdigest()], "r_", lambda: post_form(
            EDIT_URL, data, files, self.api_key, self.timeout, self.max_retries), force)

    def _cached(self, key_parts: list, prefix: str, call, force: bool) -> bytes:
        """The cached PNG for this request, or `call()`'s picture, saved to the cache.

        The key covers the cache version, model, size, quality and `key_parts` (the full
        prompt, plus the reference's hash for an edit), so any change asks again.
        """
        parts = [CACHE_VERSION, self.model, key_parts[0], self.size, self.quality, *key_parts[1:]]
        key = hashlib.sha256(json.dumps(parts).encode("utf-8")).hexdigest()
        path = self.cache_dir / f"{prefix}{key[:20]}.png" if self.cache_dir else None
        if path and path.exists() and not force:
            with self._lock:
                self.usage["images_cached"] += 1
            return path.read_bytes()
        if not self.api_key:
            raise VisionError("OPENAI_API_KEY is not set (add it to .env)")
        reply = call()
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
