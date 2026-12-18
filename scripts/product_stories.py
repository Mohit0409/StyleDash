"""Admin-curated product stories (photos and short videos) for Vibe4You.

Stories are written only by the admin service and read by the public service.
Both processes share the data root, so the index is one small JSON file that is
replaced atomically; the public side re-reads it when the file changes.

Images reuse the existing optimised product-image store (``/media/product-images``).
Videos are stored here under ``story-media`` as content-addressed MP4/WebM files.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STORY_FILE_NAME = "product-stories.json"
STORY_MEDIA_DIRECTORY_NAME = "story-media"
STORY_MEDIA_ROUTE_PREFIX = "/media/story-media/"
STORY_MEDIA_ROUTE_PATTERN = re.compile(r"^/media/story-media/([0-9a-f]{32}\.(?:mp4|webm))$")
PRODUCT_IMAGE_ROUTE_PATTERN = re.compile(r"^/media/product-images/([0-9a-f]{32}\.(?:webp|jpg|png))$")
STORY_ID_PATTERN = re.compile(r"^story_[0-9a-f]{24}$")
STORY_VIDEO_MAX_BYTES = 8 * 1024 * 1024
# base64 inflates by 4/3; leave room for the JSON envelope.
STORY_VIDEO_REQUEST_MAX_BYTES = 12 * 1024 * 1024
MAX_STORIES_PER_PRODUCT = 10
MAX_UNIVERSAL_STORIES = 30
MAX_CAPTION_LENGTH = 120
VIDEO_TYPES = {"video/mp4": "mp4", "video/webm": "webm"}
VIDEO_CONTENT_TYPES = {"mp4": "video/mp4", "webm": "video/webm"}


class StoryError(Exception):
    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def _valid_video(content: bytes, extension: str) -> bool:
    if extension == "mp4":
        # ISO base media: 4-byte box size followed by the "ftyp" box type.
        return len(content) >= 12 and content[4:8] == b"ftyp"
    if extension == "webm":
        # EBML header magic.
        return len(content) >= 4 and content[:4] == b"\x1a\x45\xdf\xa3"
    return False


# Control characters, DEL, the C1 block and the bidirectional override/isolate marks (they can make text read differently
# from what is stored). Emoji joiners and variation selectors stay allowed.
_FORBIDDEN_CAPTION_CODES = frozenset(
    set(range(0, 32)) | set(range(0x7F, 0xA0)) | {0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069}
)


def clean_caption(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise StoryError(400, "Story caption must be text.", "invalid_story_caption")
    text = " ".join(value.split())
    if len(text) > MAX_CAPTION_LENGTH or any(ord(char) in _FORBIDDEN_CAPTION_CODES for char in text):
        raise StoryError(400, f"Story caption must be {MAX_CAPTION_LENGTH} characters or fewer, without control characters.", "invalid_story_caption")
    return text


class RangeNotSatisfiable(Exception):
    pass


_RANGE_PATTERN = re.compile(r"bytes=(\d{0,12})-(\d{0,12})")


def parse_byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Single byte range of a file of ``size`` bytes.

    None means "serve the whole file": no header, another unit, several ranges, a malformed value or numbers longer than
    12 digits (all allowed to be ignored by the HTTP rules). Raises RangeNotSatisfiable when the range cannot be served.
    """
    if not header:
        return None
    match = _RANGE_PATTERN.fullmatch(header.strip())
    if match is None:
        return None
    first, last = match.groups()
    if not first and not last:
        return None
    if not first:
        suffix = int(last)
        if suffix == 0 or size == 0:
            raise RangeNotSatisfiable
        return max(0, size - suffix), size - 1
    start = int(first)
    end = min(size - 1, int(last)) if last else size - 1
    if start >= size or start > end:
        raise RangeNotSatisfiable
    return start, end


def _valid_story_record(item: Any) -> bool:
    """A record the storefront may be shown: well-formed ids, kind and a media URL of the matching kind."""
    return (
        isinstance(item, dict)
        and isinstance(item.get("id"), str)
        and STORY_ID_PATTERN.fullmatch(item["id"]) is not None
        and isinstance(item.get("productId"), str)
        and item.get("kind") in {"image", "video"}
        and isinstance(item.get("url"), str)
        and (PRODUCT_IMAGE_ROUTE_PATTERN if item["kind"] == "image" else STORY_MEDIA_ROUTE_PATTERN).fullmatch(item["url"]) is not None
    )


def _stories_for(items: list[Any], product_id: str) -> int:
    return sum(1 for item in items if isinstance(item, dict) and item.get("productId") == product_id)


def _check_story_limit(stories: list[Any], product_id: str) -> None:
    """Stories tied to a product are capped per product; site-wide stories (productId "") share one cap."""
    if product_id == "":
        if _stories_for(stories, "") >= MAX_UNIVERSAL_STORIES:
            raise StoryError(
                409,
                f"The site can have at most {MAX_UNIVERSAL_STORIES} stories. Remove one first.",
                "story_limit_reached",
            )
    elif _stories_for(stories, product_id) >= MAX_STORIES_PER_PRODUCT:
        raise StoryError(
            409,
            f"A product can have at most {MAX_STORIES_PER_PRODUCT} stories. Remove one first.",
            "story_limit_reached",
        )


class ProductStoryStore:
    def __init__(self, data_root: Path) -> None:
        self.data_root = Path(data_root)
        self.path = self.data_root / STORY_FILE_NAME
        self.media_directory = self.data_root / STORY_MEDIA_DIRECTORY_NAME
        self.image_directory = self.data_root / "product-images"
        self._lock = threading.Lock()
        self._cache_key: tuple[int, int] | None = None
        self._cache: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ io
    def _read(self) -> list[dict[str, Any]]:
        try:
            stat = self.path.stat()
        except FileNotFoundError:
            self._cache_key = None
            self._cache = []
            return []
        key = (stat.st_mtime_ns, stat.st_size)
        if key == self._cache_key:
            return self._cache
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            stories = raw.get("stories") if isinstance(raw, dict) else None
        except (OSError, ValueError):
            # Never take the storefront down because of a damaged story file.
            return self._cache
        if not isinstance(stories, list):
            stories = []
        clean = [item for item in stories if _valid_story_record(item)]
        self._cache_key = key
        self._cache = clean
        return clean

    def _read_for_write(self) -> list[dict[str, Any]]:
        """Fresh, strict read for mutations: never overwrite a file we could not parse."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except OSError:
            raise StoryError(503, "Story data could not be read. Try again.", "story_data_unreadable") from None
        try:
            raw = json.loads(text)
        except ValueError:
            raw = None
        if not isinstance(raw, dict) or not isinstance(raw.get("stories"), list):
            raise StoryError(
                503,
                "Story data is unreadable, so changes are blocked. Restore product-stories.json from backup.",
                "story_data_unreadable",
            )
        self._cache_key = None
        return list(raw["stories"])

    def _write(self, stories: list[dict[str, Any]]) -> None:
        self.data_root.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f".{STORY_FILE_NAME}.{secrets.token_hex(6)}.tmp")
        temporary.write_text(json.dumps({"stories": stories}, separators=(",", ":")), encoding="utf-8")
        try:
            os.chmod(temporary, 0o644)
        except OSError:
            pass
        os.replace(temporary, self.path)
        self._cache_key = None

    # -------------------------------------------------------------- queries
    def public_map(self) -> dict[str, list[dict[str, Any]]]:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for story in self._read():
            grouped.setdefault(story["productId"], []).append(
                {
                    "id": story["id"],
                    "kind": story["kind"],
                    "url": story["url"],
                    **({"caption": story["caption"]} if isinstance(story.get("caption"), str) and story["caption"] else {}),
                }
            )
        return grouped

    def public_list(self) -> list[dict[str, Any]]:
        """Every story, newest first. productId is "" for a story that is not tied to a product."""
        ordered = sorted(self._read(), key=lambda story: str(story.get("createdAt") or ""), reverse=True)
        return [
            {
                "id": story["id"],
                "kind": story["kind"],
                "url": story["url"],
                "productId": story["productId"],
                **({"caption": story["caption"]} if isinstance(story.get("caption"), str) and story["caption"] else {}),
            }
            for story in ordered
        ]

    def admin_list(self) -> list[dict[str, Any]]:
        return [dict(story) for story in self._read()]

    # ---------------------------------------------------------------- media
    def store_video(self, payload: dict[str, Any]) -> str:
        """Validate and save a video; returns its public ``/media/story-media`` URL."""
        if set(payload) - {"fileName", "contentType", "dataBase64", "productId", "caption"}:
            raise StoryError(400, "Invalid story upload.", "invalid_story_media")
        extension = VIDEO_TYPES.get(payload.get("contentType"))
        encoded = payload.get("dataBase64")
        if extension is None or not isinstance(encoded, str) or not encoded:
            raise StoryError(400, "Upload an MP4 or WebM video.", "invalid_story_media")
        try:
            content = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise StoryError(400, "Invalid video data.", "invalid_story_media") from None
        if not 32 <= len(content) <= STORY_VIDEO_MAX_BYTES:
            raise StoryError(413, "A story video must be 8 MB or smaller.", "story_video_too_large")
        if not _valid_video(content, extension):
            raise StoryError(400, "The uploaded file does not match its video type.", "invalid_story_media")
        self.media_directory.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.media_directory, 0o755)
        except OSError:
            pass
        digest = hashlib.sha256(content).hexdigest()[:32]
        target = self.media_directory / f"{digest}.{extension}"
        if not target.exists():
            temporary = self.media_directory / f".{digest}.{secrets.token_hex(6)}.tmp"
            temporary.write_bytes(content)
            try:
                os.chmod(temporary, 0o644)
            except OSError:
                pass
            os.replace(temporary, target)
        return f"{STORY_MEDIA_ROUTE_PREFIX}{target.name}"

    def media_file(self, request_path: str) -> tuple[Path, str] | None:
        match = STORY_MEDIA_ROUTE_PATTERN.fullmatch(request_path)
        if match is None:
            return None
        root = self.media_directory.resolve()
        target = (root / match.group(1)).resolve()
        if target.parent != root or not target.is_file():
            return None
        return target, VIDEO_CONTENT_TYPES[target.suffix.lstrip(".")]

    def _media_exists(self, kind: str, url: str) -> bool:
        if kind == "image":
            match = PRODUCT_IMAGE_ROUTE_PATTERN.fullmatch(url)
            return match is not None and (self.image_directory / match.group(1)).is_file()
        match = STORY_MEDIA_ROUTE_PATTERN.fullmatch(url)
        return match is not None and (self.media_directory / match.group(1)).is_file()

    # ------------------------------------------------------------- mutation
    def precheck(self, product_id: str, caption: Any) -> None:
        """Reject a bad caption or a full product before any media is written to disk."""
        clean_caption(caption)
        with self._lock:
            stories = self._read_for_write()
            _check_story_limit(stories, product_id)

    def add(self, product_id: str, kind: str, url: str, caption: Any, admin_id: str) -> dict[str, Any]:
        if kind not in {"image", "video"}:
            raise StoryError(400, "A story must be an image or a video.", "invalid_story_kind")
        if not isinstance(product_id, str) or not 0 <= len(product_id) <= 128:
            raise StoryError(400, "Invalid story product.", "invalid_story_product")
        if not isinstance(url, str) or not self._media_exists(kind, url):
            raise StoryError(400, "The story media is unavailable. Upload it again.", "invalid_story_media")
        clean = clean_caption(caption)
        with self._lock:
            stories = self._read_for_write()
            _check_story_limit(stories, product_id)
            # Re-checked under the lock: a concurrent removal may have deleted a shared video file since the check above.
            if not self._media_exists(kind, url):
                raise StoryError(400, "The story media is unavailable. Upload it again.", "invalid_story_media")
            # The admin id is NOT stored here (this file is readable by the public service); the admin audit log records who added it.
            story = {
                "id": "story_" + secrets.token_hex(12),
                "productId": product_id,
                "kind": kind,
                "url": url,
                "caption": clean,
                "createdAt": datetime.now(timezone.utc).isoformat(),
            }
            stories.append(story)
            self._write(stories)
        return dict(story)

    def remove(self, story_id: str) -> dict[str, Any]:
        if not isinstance(story_id, str) or not STORY_ID_PATTERN.fullmatch(story_id):
            raise StoryError(404, "Story not found.", "story_not_found")
        with self._lock:
            stories = self._read_for_write()
            removed = next((story for story in stories if isinstance(story, dict) and story.get("id") == story_id), None)
            if removed is None:
                raise StoryError(404, "Story not found.", "story_not_found")
            remaining = [story for story in stories if not (isinstance(story, dict) and story.get("id") == story_id)]
            self._write(remaining)
            # A removed VIDEO leaves the public site with the story: the file is deleted unless another story still uses it.
            # (Photos live in the shared product-images folder, which product listings also use, so they are never deleted.)
            if removed.get("kind") == "video" and isinstance(removed.get("url"), str):
                if not any(isinstance(story, dict) and story.get("url") == removed["url"] for story in remaining):
                    self._delete_video(removed["url"])
        return {key: removed.get(key) for key in ("id", "productId", "kind", "url", "caption", "createdAt")}

    def _delete_video(self, url: str) -> None:
        match = STORY_MEDIA_ROUTE_PATTERN.fullmatch(url)
        if match is None:
            return
        root = self.media_directory.resolve()
        target = (root / match.group(1)).resolve()
        if target.parent != root:
            return
        try:
            target.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass  # a leftover file is harmless; the story is already gone
