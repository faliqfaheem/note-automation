"""OpenAI calls with a strict JSON schema, retries and an on-disk cache.

VisionClient sends a page image (pass 2); TextClient sends text only (the
planner, the writer and the design). Both cache every answer under _work/.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import threading
import time
from pathlib import Path

import requests

API_URL = "https://api.openai.com/v1/responses"
CACHE_VERSION = 1
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}


class VisionError(RuntimeError):
    """A model call that failed and will not succeed by retrying."""


def _sha256(data: bytes) -> str:
    """Hex SHA-256 of some bytes."""
    return hashlib.sha256(data).hexdigest()


def _output_text(data: dict) -> str:
    """The text of a Responses API answer, or VisionError on a refusal or cut-off."""
    if data.get("status") == "incomplete":
        raise VisionError(f"answer incomplete: {data.get('incomplete_details')}")
    parts = []
    for item in data.get("output") or []:
        if item.get("type") != "message":
            continue
        for content in item.get("content") or []:
            if content.get("type") == "refusal":
                raise VisionError(f"model refused: {content.get('refusal', '')[:200]}")
            if content.get("type") == "output_text":
                parts.append(content.get("text", ""))
    if not parts:
        raise VisionError("answer has no output text")
    return "".join(parts)


def post_json(url, body, api_key, timeout=300, max_retries=5) -> dict:
    """POST `body` as JSON to an OpenAI endpoint and return the JSON reply.

    Retries timeouts, 429 and 5xx (honouring retry-after); any other 4xx is final.

    Raises:
        VisionError: A non-retryable error, an exhausted quota, or retries used up.
    """
    return _post(url, api_key, timeout, max_retries, json=body,
                 headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})


def post_form(url, data, files, api_key, timeout=300, max_retries=5) -> dict:
    """POST a multipart form (fields `data`, uploads `files`) and return the JSON reply.

    Same retries as post_json. `files` maps a field name to (filename, bytes, mime type).
    """
    return _post(url, api_key, timeout, max_retries, data=data, files=files,
                 headers={"Authorization": f"Bearer {api_key}"})


def _post(url, api_key, timeout, max_retries, **request) -> dict:
    """POST with retries (timeouts, 429, 5xx) and return the JSON reply.

    Raises:
        VisionError: A non-retryable error, an exhausted quota, or retries used up.
    """
    last = ""
    for attempt in range(1, max_retries + 1):
        wait = min(2 ** attempt, 30)
        try:
            r = requests.post(url, timeout=timeout, **request)
        except requests.RequestException as e:
            last = f"{type(e).__name__}: {e}"
        else:
            if r.status_code in RETRY_STATUS:
                if r.status_code == 429 and "insufficient_quota" in r.text:
                    raise VisionError("OpenAI quota exhausted (insufficient_quota)")
                last = f"HTTP {r.status_code}: {r.text[:200]}"
                with contextlib.suppress(ValueError):      # retry-after may be a date
                    wait = float(r.headers.get("retry-after", wait))
            elif r.status_code >= 400:
                raise VisionError(f"HTTP {r.status_code}: {r.text[:300]}")
            else:
                return r.json()
        if attempt < max_retries:
            time.sleep(wait)
    raise VisionError(f"gave up after {max_retries} attempts: {last}")


class VisionClient:
    """Sends one page image and a prompt; returns the model's JSON.

    Answers are cached as `<cache_dir>/<name>.json` together with a key built
    from the model, prompt, schema and image, so a re-run with nothing changed
    makes no call, and a changed prompt or page is asked again.

    Args:
        model (str): OpenAI model name.
        cache_dir (Path | None): Where answers are cached; None disables the cache.
        api_key (str | None): Defaults to $OPENAI_API_KEY.
        timeout (int): Seconds per HTTP request.
        max_retries (int): Attempts per call for timeouts, 429 and 5xx.
    """

    def __init__(self, model, cache_dir=None, api_key=None, timeout=300, max_retries=5):
        """Set up the client; nothing is sent until ask()."""
        self.model = model
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.timeout = timeout
        self.max_retries = max_retries
        self.usage = {"calls": 0, "cached": 0, "input_tokens": 0, "output_tokens": 0}
        self._lock = threading.Lock()

    def cache_key(self, prompt, schema, image_png) -> str:
        """Hash of everything that changes the answer: cache version, model, prompt, schema and image."""
        payload = json.dumps([CACHE_VERSION, self.model, prompt, schema,
                              _sha256(image_png or b"")], sort_keys=True)
        return _sha256(payload.encode("utf-8"))

    def ask(self, prompt, schema, image_png, name, force=False) -> dict:
        """Ask about one image and return the parsed JSON answer.

        Args:
            prompt (str): Instructions.
            schema (dict): Strict JSON schema the answer must follow.
            image_png (bytes): The image.
            name (str): Cache file name, e.g. "p003".
            force (bool): Ignore a cached answer.

        Raises:
            VisionError: No API key, a non-retryable error, or retries used up.
        """
        return self._ask(prompt, schema, image_png, name, force)

    def _ask(self, prompt, schema, image_png, name, force) -> dict:
        """ask() with the image optional (None = text only)."""
        key = self.cache_key(prompt, schema, image_png)
        path = self.cache_dir / f"{name}.json" if self.cache_dir else None
        if path and path.exists() and not force:
            try:
                entry = json.loads(path.read_text(encoding="utf-8"))
                if entry.get("key") == key:
                    with self._lock:
                        self.usage["cached"] += 1
                    return entry["result"]
            except (ValueError, KeyError):
                pass   # unreadable cache entry: ask again
        if not self.api_key:
            raise VisionError("OPENAI_API_KEY is not set (add it to .env)")
        content = [{"type": "input_text", "text": prompt}]
        if image_png:
            content.append({"type": "input_image", "detail": "high",
                            "image_url": "data:image/png;base64,"
                                         + base64.b64encode(image_png).decode()})
        body = {
            "model": self.model,
            "input": [{"role": "user", "content": content}],
            "text": {"format": {"type": "json_schema", "name": "answer", "strict": True,
                                "schema": schema}},
        }
        result = self._post(body)
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"key": key, "model": self.model, "result": result},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, path)
        return result

    def _post(self, body) -> dict:
        """Send one request, count its tokens and return the parsed answer.

        A reply that is not JSON is asked once more before giving up.
        """
        last = ""
        for _ in range(2):        # a reply that is not JSON is asked once more
            data = post_json(API_URL, body, self.api_key, self.timeout, self.max_retries)
            usage = data.get("usage") or {}
            with self._lock:
                self.usage["calls"] += 1
                self.usage["input_tokens"] += usage.get("input_tokens", 0)
                self.usage["output_tokens"] += usage.get("output_tokens", 0)
            try:
                return json.loads(_output_text(data))
            except ValueError as e:
                last = f"answer is not JSON: {e}"
        raise VisionError(last)


class TextClient(VisionClient):
    """Like VisionClient, but the question is text only (planner, writer, design)."""

    def ask(self, prompt, schema, name, force=False) -> dict:
        """Ask a text-only question and return the parsed JSON answer (see VisionClient.ask)."""
        return self._ask(prompt, schema, None, name, force)
