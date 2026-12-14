from __future__ import annotations

import json
import os
import secrets
import urllib.parse
import urllib.request
from typing import Any

from fastapi import HTTPException

PLANTNET_URL = "https://my-api.plantnet.org/v2/identify/all"
PLANTNET_TIMEOUT = 10
PLANTNET_RESULTS = 5
PLANTNET_MEDIA = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".heic": "image/heic"}


def plantnet_key() -> str:
    return os.getenv("PLANTS_PLANTNET_API_KEY", "").strip()


def plantnet_identify(data: bytes, ext: str, key: str) -> dict[str, Any]:
    """Ask Pl@ntNet what a photo shows. Raises HTTPException with a plain reason on failure."""
    boundary = "plants" + secrets.token_hex(12)
    body = b"\r\n".join([
        f"--{boundary}".encode(),
        f'Content-Disposition: form-data; name="images"; filename="photo{ext}"'.encode(),
        f"Content-Type: {PLANTNET_MEDIA.get(ext, 'image/jpeg')}".encode(),
        b"",
        data,
        f"--{boundary}".encode(),
        b'Content-Disposition: form-data; name="organs"',
        b"",
        b"auto",
        f"--{boundary}--".encode(),
        b"",
    ])
    req = urllib.request.Request(
        f"{PLANTNET_URL}?api-key={urllib.parse.quote(key)}",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": "plants-self-hosted/0.1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=PLANTNET_TIMEOUT) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise HTTPException(502, "Pl@ntNet rejected the API key. Check PLANTS_PLANTNET_API_KEY.")
        if e.code == 429:
            raise HTTPException(429, "The Pl@ntNet daily identification limit was reached. The free plan resets each day.")
        if e.code in (400, 404, 413, 415):
            raise HTTPException(400, "Pl@ntNet couldn't read that photo. Try a sharp, close-up photo of leaves or flowers.")
        raise HTTPException(503, "Pl@ntNet is having trouble right now. Try again later.")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise HTTPException(503, "Pl@ntNet didn't answer in time. Check the server can reach the internet, then try again.")
