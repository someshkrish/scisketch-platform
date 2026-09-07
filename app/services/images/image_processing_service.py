"""Port of scisketch-utils/app/routes/image_processing.py's business logic.

Same decompression-bomb guard, same crop/thumbnail/icon generation, same S3 key convention
(`thumbnails/{basename}`, `icons/{basename}` in the SAME bucket as the source image —
S3_BUCKET/"protein-assets", not the download bucket; this distinction is exactly the kind of
thing a copy-paste refactor could silently invert, see migration plan's test list).
"""
from __future__ import annotations

import io

from PIL import Image, ImageFile

from app.config import Settings
from app.interfaces.storage_backend import StorageBackend

# Guard against decompression bombs: cap the number of pixels Pillow will decode so a small,
# highly-compressed image cannot blow up into gigabytes of RAM. ~64 MP covers legitimate
# protein snapshots with plenty of headroom.
MAX_IMAGE_PIXELS = 64_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
# Refuse to silently load truncated/corrupt images.
ImageFile.LOAD_TRUNCATED_IMAGES = False


class ImageTooLargeError(ValueError):
    def __init__(self, width: int, height: int) -> None:
        super().__init__(f"Image exceeds maximum allowed dimensions ({width}x{height})")
        self.width = width
        self.height = height


def crop_to_content(img: Image.Image) -> Image.Image:
    """Crops the image to the non-transparent/non-background bounding box."""
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    bbox = img.getbbox()
    return img.crop(bbox) if bbox else img


class ProcessedImage:
    __slots__ = (
        "original_key",
        "original_size",
        "thumb_md_key",
        "thumb_md_size",
        "thumb_sm_key",
        "thumb_sm_size",
    )

    def __init__(
        self,
        original_key: str,
        original_size: int,
        thumb_md_key: str,
        thumb_md_size: int,
        thumb_sm_key: str,
        thumb_sm_size: int,
    ) -> None:
        self.original_key = original_key
        self.original_size = original_size
        self.thumb_md_key = thumb_md_key
        self.thumb_md_size = thumb_md_size
        self.thumb_sm_key = thumb_sm_key
        self.thumb_sm_size = thumb_sm_size


def process_image(
    *,
    backend: StorageBackend,
    settings: Settings,
    original_key: str,
) -> ProcessedImage:
    bucket = settings.S3_BUCKET
    raw_bytes = backend.load(bucket=bucket, key=original_key)
    img = Image.open(io.BytesIO(raw_bytes))

    # Reject oversized images before decoding pixels (decompression-bomb guard).
    width, height = img.size
    if width * height > MAX_IMAGE_PIXELS:
        raise ImageTooLargeError(width, height)

    cropped_img = crop_to_content(img)
    basename = original_key.split("/")[-1]

    thumb_md = cropped_img.copy()
    thumb_md.thumbnail((512, 512))
    thumb_md_io = io.BytesIO()
    thumb_md.save(thumb_md_io, format="PNG")
    thumb_md_bytes = thumb_md_io.getvalue()
    thumb_md_key = f"thumbnails/{basename}"

    thumb_sm = cropped_img.copy()
    thumb_sm.thumbnail((128, 128))
    thumb_sm_io = io.BytesIO()
    thumb_sm.save(thumb_sm_io, format="PNG")
    thumb_sm_bytes = thumb_sm_io.getvalue()
    thumb_sm_key = f"icons/{basename}"

    cropped_io = io.BytesIO()
    cropped_img.save(cropped_io, format="PNG")
    cropped_bytes = cropped_io.getvalue()

    backend.save(bucket=bucket, key=original_key, data=cropped_bytes, content_type="image/png")
    backend.save(bucket=bucket, key=thumb_md_key, data=thumb_md_bytes, content_type="image/png")
    backend.save(bucket=bucket, key=thumb_sm_key, data=thumb_sm_bytes, content_type="image/png")

    return ProcessedImage(
        original_key=original_key,
        original_size=len(cropped_bytes),
        thumb_md_key=thumb_md_key,
        thumb_md_size=len(thumb_md_bytes),
        thumb_sm_key=thumb_sm_key,
        thumb_sm_size=len(thumb_sm_bytes),
    )
