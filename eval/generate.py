import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent / "backend"))
from app.speech import speak

for row in json.loads((root / "labels.json").read_text(encoding="utf8")):
    target = root / (row["id"] + ".mp3")
    if not target.exists():
        temp = target.with_suffix(".part")
        speak(row["text"], row["language"], temp)
        temp.replace(target)
        print(row["id"], flush=True)
