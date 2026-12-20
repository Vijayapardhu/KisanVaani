import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Callable, TypeVar

import httpx
from dotenv import load_dotenv

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent / "backend"))
from app.groq import Fields
from app.sarvam import extract, transcribe

T = TypeVar("T")


def with_quota_wait(call: Callable[[], T]) -> T:
    for attempt in range(4):
        try:
            return call()
        except httpx.HTTPStatusError as exc:
            retry = exc.response.headers.get("retry-after")
            if exc.response.status_code != 429 or not retry or attempt == 3:
                raise
            seconds = float(retry) + 1
            print(f"Sarvam quota reached. Retry in {seconds:.1f}s", flush=True)
            if seconds > 120:
                raise
            time.sleep(seconds)
    raise RuntimeError("Retry limit exceeded")


load_dotenv(root.parent / ".env")
key = os.environ["SARVAM_API_KEY"]
if not key:
    raise SystemExit("Set SARVAM_API_KEY in .env")
hits: Counter[str] = Counter()
rows = json.loads((root / "labels.json").read_text(encoding="utf8"))
for row in rows:
    audio = (root / (row["id"] + ".mp3")).read_bytes()
    note = with_quota_wait(lambda: transcribe(key, audio, "mp3"))
    result = with_quota_wait(lambda: extract(key, note.text, None)).model_dump(
        mode="json"
    )
    print(row["id"], "evaluated", flush=True)
    for field, value in Fields.model_validate(row["expected"]).model_dump(mode="json").items():
        hits[field] += int(str(result[field]).casefold() == str(value).casefold())
for field in Fields.model_fields:
    print(field, f"{hits[field] / len(rows):.1%}")
score = sum(hits.values()) / (len(rows) * len(Fields.model_fields))
print("Overall", f"{score:.1%}")
sys.exit(int(score < 0.85))
