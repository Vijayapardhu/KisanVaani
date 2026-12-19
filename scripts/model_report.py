import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
digest = hashlib.sha256((root / "backend/app/damage.pt").read_bytes()).hexdigest()
for folder in [root / "backend", root]:
    data = json.loads((folder / "metrics.json").read_text())
    print(folder.name, "installed" if data["checkpoint_sha256"] == digest else "different checkpoint")
    print(json.dumps(data, indent=2))
