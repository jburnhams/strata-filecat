"""Thumbnails and previews for the web app, cached on disk.

A picture whose sensitive score is at or above the threshold is served *blurred* unless the caller asks to reveal it, and
that is decided here on the server, so an <img> URL pasted somewhere never shows more than the page would. The blur is
a shrink to a handful of pixels and back up: no detail survives, unlike a light Gaussian blur. Blurred and revealed
versions are cached apart. The cache key is the file row id (a changed file is a new row), the size and the variant,
so nothing in the cache needs invalidating. The server hands out a signed link per cache path and serves it from disk
(strata_python.links); a missing one is made by `render` and kept atomically there.

Pictures come from Pillow (HEIC/AVIF with pillow-heif when installed); a video gives one frame, cut with ffmpeg at 30 % of
its duration, like the sensitive scorer's frames. Anything else has no thumbnail (the caller answers 404).
"""

import io
import os
import re
import shutil
import subprocess
import tempfile

from .sensitive import VIDEO_EXTS
from .visual import EXTS, _register_heif

SIZES = {"small": 320, "large": 1600}
BLUR_PX = 12  # the longest side of the blurred picture before it is scaled up again


class NoThumbnail(Exception):
    """The file cannot be shown as a picture (not an image or video, or it cannot be decoded)."""


def warm() -> None:
    """Load Pillow's format plugins (and HEIF) once, before any request: Pillow loads them lazily on the first `open`, and
    when several first requests run in worker threads at once that lazy load is not thread-safe (a KeyError from inside
    Pillow, answered as a 404). The server calls this when it starts (`server.app.main`), so `filecat openapi` needs no Pillow."""
    try:
        from PIL import Image
    except ImportError:  # no Pillow: thumbnails answer "no thumbnail" later; nothing to warm
        return
    Image.init()
    _register_heif()


def kind_of(path: str) -> str:
    p = path.lower()
    if p.endswith(VIDEO_EXTS):
        return "video"
    if p.endswith(EXTS):
        return "image"
    return "other"


def _video_frame(path: str) -> bytes:
    if not shutil.which("ffmpeg"):
        raise NoThumbnail("ffmpeg is not installed")
    try:
        dur = float(
            subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
            ).stdout.strip()
        )
        with tempfile.TemporaryDirectory(prefix="filecat-thumb-") as d:
            out = os.path.join(d, "f.jpg")
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    f"{dur * 0.3:.2f}",
                    "-i",
                    path,
                    "-frames:v",
                    "1",
                    "-q:v",
                    "3",
                    out,
                ],
                capture_output=True,
                timeout=120,
                check=True,
            )
            with open(out, "rb") as fh:
                return fh.read()
    except (subprocess.SubprocessError, ValueError, OSError) as e:
        raise NoThumbnail(f"no frame: {e}") from e


def render(path: str, size: int, blur: bool) -> bytes:
    """JPEG bytes of the file's picture, longest side at most `size`, blurred when asked."""
    from PIL import Image, ImageOps
    from strata_python import images

    _register_heif()
    kind = kind_of(path)
    if kind == "other":
        raise NoThumbnail("not a picture or video")
    try:
        src = io.BytesIO(_video_frame(path)) if kind == "video" else path
        with Image.open(src) as im:
            im.draft("RGB", (size * 2, size * 2))
            im = images.to_srgb(ImageOps.exif_transpose(im)).convert("RGB")  # Display P3 and Adobe RGB, not dull
            im.thumbnail((size, size), Image.Resampling.LANCZOS)
            if blur:
                small = im.copy()
                small.thumbnail((BLUR_PX, BLUR_PX), Image.Resampling.BOX)
                im = small.resize(im.size, Image.Resampling.BICUBIC)
            out = io.BytesIO()
            im.save(out, "JPEG", quality=80)
            return out.getvalue()
    except NoThumbnail:
        raise
    except Exception as e:  # corrupt or unsupported: this file only
        raise NoThumbnail(f"cannot decode: {type(e).__name__}") from e


def cache_path(file_id: int, size_name: str, blur: bool) -> str:
    """Where a thumbnail lives in the cache, relative and with `/`: also the path its signed link names."""
    return f"{file_id // 1000}/{file_id}-{size_name}-{'b' if blur else 'r'}.jpg"


_CACHED = re.compile(r"(\d+)/(\d+)-(small|large)-([br])\.jpg")


def parse_cache_path(path: str) -> tuple[int, str, bool] | None:
    """(file id, size name, blurred) of a cache path, or None when it is not one."""
    m = _CACHED.fullmatch(path)
    if m is None or int(m[1]) != int(m[2]) // 1000:
        return None
    return int(m[2]), m[3], m[4] == "b"
