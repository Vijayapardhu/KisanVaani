from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from struct import error as StructError

import imagehash
import piexif
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 24_000_000


@dataclass
class Photo:
    original: bytes
    image: Image.Image
    latitude: float
    longitude: float
    taken_at: datetime
    phash: str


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


def parse_photo(data: bytes, content_type: str | None) -> Photo:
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
    try:
        tags = piexif.load(data)
        gps = tags["GPS"]
        lat = coordinate(gps[2], gps[1], (b"N", b"S"), 90)
        lon = coordinate(gps[4], gps[3], (b"E", b"W"), 180)
        stamp = tags["Exif"][piexif.ExifIFD.DateTimeOriginal].decode("ascii")
        captured = datetime.strptime(stamp, "%Y:%m:%d %H:%M:%S")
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
    return Photo(data, image, lat, lon, captured, str(imagehash.phash(image)))


def near_duplicate(first: str, second: str) -> bool:
    return (int(first, 16) ^ int(second, 16)).bit_count() <= 5
