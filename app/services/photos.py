from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app import config
from app.config import PHOTO_MAX_BYTES, STORED_NAME_RE, UPLOAD_CHUNK


def photo_path(stored: str) -> Path:
    if not isinstance(stored, str) or not STORED_NAME_RE.fullmatch(stored):
        raise HTTPException(404, "Photo is missing")
    path = (config.PHOTOS_DIR / stored).resolve()
    if path.parent != config.PHOTOS_DIR.resolve():
        raise HTTPException(404, "Photo is missing")
    return path


def unlink_photo(stored: str | None) -> None:
    if isinstance(stored, str) and STORED_NAME_RE.fullmatch(stored):
        (config.PHOTOS_DIR / stored).unlink(missing_ok=True)


def sniff_image(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc"):
        return ".heic"
    return None


async def read_photo_upload(file: UploadFile) -> tuple[bytes, str]:
    """Bytes and extension of an uploaded photo, with the same size and type checks everywhere."""
    chunks, total = [], 0
    while True:
        chunk = await file.read(UPLOAD_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > PHOTO_MAX_BYTES:
            raise HTTPException(400, "Photos are limited to 10 MB")
        chunks.append(chunk)
    data = b"".join(chunks)
    ext = sniff_image(data)
    if not ext:
        raise HTTPException(400, "Photos must be JPEG, PNG, WebP, GIF, or HEIC")
    return data, ext


async def save_photo(file: UploadFile) -> str:
    data, ext = await read_photo_upload(file)
    name = secrets.token_hex(16) + ext
    (config.PHOTOS_DIR / name).write_bytes(data)
    return name
