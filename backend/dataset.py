import hashlib
import json
import time
from pathlib import Path

import httpx
from app.model import LABELS, PREPROCESS
from PIL import Image
from torchvision.datasets import ImageFolder

ROOT = Path(__file__).parent / "dataset"
FOLDERS = [name.replace("/", "_") for name in LABELS]


def dataset(split: str) -> ImageFolder:
    data = ImageFolder(ROOT / split, transform=PREPROCESS)
    if data.classes != FOLDERS:
        raise ValueError(f"Expected {FOLDERS}")
    return data


def download() -> None:
    manifest = json.loads(Path(__file__).with_name("sources.json").read_text())
    for row in manifest:
        dest = ROOT / row["path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            data = dest.read_bytes()
        else:
            time.sleep(7)
            result = httpx.get(
                row["url"],
                timeout=45,
                follow_redirects=True,
                headers={
                    "User-Agent": "KisanVaani/1.0 (educational crop image benchmark)"
                },
            )
            result.raise_for_status()
            data = result.content
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"Image digest changed for {dest}")
        dest.write_bytes(data)
        with Image.open(dest) as image:
            image.verify()


if __name__ == "__main__":
    download()
