"""Bounded validation of Telegram-delivered estimate/portfolio photos.

The website itself has no file upload endpoint. It directs the customer to
Telegram; validate the bytes there before storing or forwarding a file ID.
"""
from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import PurePath

from PIL import Image, UnidentifiedImageError

MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_PHOTO_PIXELS = 24_000_000
MIME_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".avif", ".heic", ".bmp", ".tif", ".tiff"}
PHOTO_REJECTED = ("Не вдалося безпечно перевірити фото. Надішліть JPEG, PNG або WebP до 8 МБ "
                  "як звичайне фото у Telegram. Не передавайте паролі чи інші конфіденційні дані.")


class PhotoValidationError(ValueError):
    pass


class BoundedBuffer(BytesIO):
    def write(self, data):
        if self.tell() + len(data) > MAX_PHOTO_BYTES:
            raise PhotoValidationError("photo_too_large")
        return super().write(data)


def validate_photo_bytes(data: bytes, declared_mime: str | None = None) -> str:
    if not 0 < len(data) <= MAX_PHOTO_BYTES:
        raise PhotoValidationError("photo_size")
    if data.startswith(b"\xff\xd8\xff"):
        actual = "JPEG"
        if not data.endswith(b"\xff\xd9"):
            raise PhotoValidationError("photo_trailing_data")
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        actual = "PNG"
        if not data.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82"):
            raise PhotoValidationError("photo_trailing_data")
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        actual = "WEBP"
        if int.from_bytes(data[4:8], "little") + 8 != len(data):
            raise PhotoValidationError("photo_trailing_data")
    else:
        raise PhotoValidationError("photo_signature")
    if declared_mime is not None and MIME_FORMATS.get(declared_mime.lower()) != actual:
        raise PhotoValidationError("mime_mismatch")
    try:
        # Verify the image format and structure, then decode to reject malformed
        # images that merely match magic bytes. Pixel bounds precede decoding.
        with Image.open(BytesIO(data), formats=[actual]) as image:
            if image.format != actual or not 0 < image.width * image.height <= MAX_PHOTO_PIXELS:
                raise PhotoValidationError("photo_dimensions")
            if getattr(image, "n_frames", 1) != 1:
                raise PhotoValidationError("photo_animation")
            image.verify()
        with Image.open(BytesIO(data), formats=[actual]) as image:
            image.load()
    except (OSError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise PhotoValidationError("invalid_photo") from exc
    return actual


# Avoid several decompressions monopolizing a small Render instance.
_decode_slots = asyncio.Semaphore(2)


async def verify_telegram_photo(message) -> bool | None:
    photos = getattr(message, "photo", None)
    doc = getattr(message, "document", None)
    mime = None
    if photos:
        attachment = photos[-1]
    elif doc and ((doc.mime_type or "").lower().startswith("image/")
                  or PurePath(doc.file_name or "").suffix.lower() in IMAGE_SUFFIXES):
        attachment = doc
        mime = (doc.mime_type or "").lower()
        if mime not in MIME_FORMATS:
            return False
    else:
        return None  # Not an image upload; other message types stay unchanged.
    size = getattr(attachment, "file_size", None)
    if size is not None and not 0 < size <= MAX_PHOTO_BYTES:
        return False
    if photos and getattr(attachment, "width", 0) * getattr(attachment, "height", 0) > MAX_PHOTO_PIXELS:
        return False
    try:
        async with _decode_slots:
            with BoundedBuffer() as buffer:
                await message.bot.download(attachment, destination=buffer, timeout=10)
                return bool(await asyncio.to_thread(validate_photo_bytes, buffer.getvalue(), mime))
    except Exception:
        # Do not include Telegram file URL, file_id or private data in logs.
        return False
