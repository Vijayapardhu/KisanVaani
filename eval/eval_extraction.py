import json
import os
import sys
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent / "backend"))
from app.groq import Fields, extract, transcribe

load_dotenv(root.parent / ".env")
key = os.environ["GROQ_API_KEY"]
if not key:
    raise SystemExit("Set GROQ_API_KEY in .env")
hits: Counter[str] = Counter()
rows = json.loads((root / "labels.json").read_text(encoding="utf8"))
for row in rows:
    audio = (root / (row["id"] + ".mp3")).read_bytes()
    note = transcribe(key, audio, "mp3")
    result = extract(key, note.text, None).model_dump(mode="json")
    for field, value in row["expected"].items():
        hits[field] += int(str(result[field]).casefold() == str(value).casefold())
for field in Fields.model_fields:
    print(field, f"{hits[field] / len(rows):.1%}")
score = sum(hits.values()) / (len(rows) * len(Fields.model_fields))
print("Overall", f"{score:.1%}")
sys.exit(int(score < 0.85))
