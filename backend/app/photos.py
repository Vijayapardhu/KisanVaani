from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from math import isfinite
from struct import error as StructError

import imagehash
import piexif
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 24_000_000
LIVE_MAX_ACCURACY_M = 500.0
LIVE_WEAK_ACCURACY_M = 100.0
LIVE_MAX_AGE_SECONDS = 120
LIVE_FUTURE_SKEW_SECONDS = 10


@dataclass
class Photo:
    original: bytes
    image: Image.Image
    latitude: float
    longitude: float
    taken_at: datetime
    phash: str
    source: str = "exif"
    accuracy_m: float | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    device_hash: str | None = None


def coordinate(
    parts: tuple[tuple[int, int], ...],
    ref: bytes,
    axis: tuple[bytes, bytes],
    limit: int,
) -> float:
    degrees, minutes, seconds = (a / b for a, b in parts)
    if ref not in axis or not (0 <= minutes < 60 and 0 <= seconds < 60):
        raise ValueError("Invalid coordinates")
    value = degrees + minutes / 60 + seconds / 3600
    if not 0 <= value <= limit:
        raise ValueError("Out of range")
    return -value if ref == axis[1] else value


def read_photo(upload: UploadFile) -> Photo:
    return parse_photo(upload.file.read(MAX_BYTES + 1), upload.content_type)


def read_photo_from_raw(data: bytes, content_type: str | None) -> Photo:
    return parse_photo(data, content_type)


def read_live_photo(
    upload: UploadFile,
    latitude: float,
    longitude: float,
    taken_at: datetime,
    accuracy_m: float | None,
    source: str = "live",
) -> Photo:
    return parse_live_photo(
        upload.file.read(MAX_BYTES + 1),
        upload.content_type,
        latitude,
        longitude,
        taken_at,
        accuracy_m,
        source,
    )


def jpeg_image(data: bytes, content_type: str | None) -> tuple[Image.Image, str]:
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "tooLarge")
    if content_type != "image/jpeg" or not data.startswith(b"\xff\xd8\xff"):
        raise HTTPException(415, "jpegOnly")
    try:
        with Image.open(BytesIO(data), formats=["JPEG"]) as source:
            if source.width * source.height > MAX_PIXELS:
                raise HTTPException(413, "tooLarge")
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((512, 512))
    except (
        Image.DecompressionBombError,
        OSError,
        ValueError,
        SyntaxError,
        StructError,
        IndexError,
    ) as error:
        raise HTTPException(415, "jpegOnly") from error
    return image, str(imagehash.phash(image))


def parse_photo(data: bytes, content_type: str | None) -> Photo:
    image, phash = jpeg_image(data, content_type)
    camera_make = None
    camera_model = None
    device_hash = None
    try:
        tags = piexif.load(data)
        gps = tags["GPS"]
        lat = coordinate(gps[2], gps[1], (b"N", b"S"), 90)
        lon = coordinate(gps[4], gps[3], (b"E", b"W"), 180)
        stamp = tags["Exif"][piexif.ExifIFD.DateTimeOriginal].decode("ascii")
        captured = datetime.strptime(stamp, "%Y:%m:%d %H:%M:%S")
        ifd0 = tags.get("0th", {})
        camera_make = ifd0.get(piexif.ImageIFD.Make)
        if isinstance(camera_make, bytes):
            camera_make = camera_make.decode("ascii", errors="ignore").strip()
        camera_model = ifd0.get(piexif.ImageIFD.Model)
        if isinstance(camera_model, bytes):
            camera_model = camera_model.decode("ascii", errors="ignore").strip()
        device_input = f"{camera_make}|{camera_model}|{phash}".encode()
        device_hash = sha256(device_input).hexdigest()
    except (
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
        ValueError,
        ZeroDivisionError,
        StructError,
        piexif.InvalidImageDataError,
    ) as error:
        raise HTTPException(422, "missingExif") from error
    return Photo(data, image, lat, lon, captured, phash, camera_make=camera_make, camera_model=camera_model, device_hash=device_hash)


def parse_live_photo(
    data: bytes,
    content_type: str | None,
    latitude: float,
    longitude: float,
    taken_at: datetime,
    accuracy_m: float | None,
    source: str = "live",
) -> Photo:
    if (
        not isfinite(latitude)
        or not isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        raise HTTPException(422, "locationWeak")
    if accuracy_m is not None and (
        not isfinite(accuracy_m) or not 0 < accuracy_m <= LIVE_MAX_ACCURACY_M
    ):
        raise HTTPException(422, "locationWeak")
    image, phash = jpeg_image(data, content_type)
    return Photo(
        data,
        image,
        latitude,
        longitude,
        taken_at,
        phash,
        source=source,
        accuracy_m=accuracy_m,
    )


def near_duplicate(first: str, second: str) -> bool:
    return (int(first, 16) ^ int(second, 16)).bit_count() <= 5


def compress_jpeg(data: bytes, max_dim: int = 1600, quality: int = 85) -> bytes:
    """Re-encode a JPEG at bounded dimensions and quality to reduce storage."""
    with Image.open(BytesIO(data), formats=["JPEG"]) as source:
        source.load()
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((max_dim, max_dim))
        out = BytesIO()
        image.save(out, "JPEG", quality=quality, optimize=True)
        return out.getvalue()


def scan_for_malware(data: bytes) -> None:
    """Heuristic scan for embedded scripts or suspicious content in uploaded images.

    Scans only EXIF user comments to avoid false positives on JPEG binary data.
    Can be extended to call ClamAV when available.
    """
    try:
        import piexif
        tags = piexif.load(data)
        # Scan EXIF user comment
        exif_ifd = tags.get("Exif", {})
        comment = exif_ifd.get(piexif.ExifIFD.UserComment)
        if comment:
            if isinstance(comment, bytes):
                comment_str = comment.decode("utf-8", errors="ignore").lower()
            else:
                comment_str = str(comment).lower()
            suspicious = ["<?php", "<script", "eval(", "system(", "exec(",
                          "/bin/sh", "cmd.exe"]
            for sig in suspicious:
                if sig in comment_str:
                    raise HTTPException(400, "maliciousContent")
    except Exception:
        # If EXIF parsing fails, skip scan (image may not have EXIF)
        pass
