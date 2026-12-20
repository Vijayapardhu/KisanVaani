import csv, time, os, httpx
from collections import Counter
from common import root, save
from dotenv import dotenv_values
from app.sarvam import MODEL, extract

key = os.getenv("SARVAM_API_KEY") or dotenv_values(root / ".env").get("SARVAM_API_KEY")
if not key:
    raise SystemExit("SARVAM_API_KEY required")
rows = list(
    csv.DictReader((root / "eval/extraction_samples.csv").open(encoding="utf8"))
)
fields = list(rows[0])[2:]
hits = Counter()
errors = Counter()
for row in rows:
    try:
        for attempt in range(5):
            try:
                data = extract(key, row["utterance"], None).model_dump(mode="json")
                break
            except httpx.HTTPStatusError as e:
                if e.response.status_code != 429 or attempt == 4:
                    raise
                delay = float(e.response.headers.get("retry-after", "10"))
                if delay > 90:
                    raise
                time.sleep(max(5, delay + 1))
    except httpx.HTTPStatusError as e:
        errors[str(e.response.status_code)] += 1
    except (httpx.HTTPError, ValueError) as e:
        errors[type(e).__name__] += 1
    else:
        for field in fields:
            value = data[field]
            hits[field] += (
                value == float(row[field])
                if field == "area_acres"
                else str(value).casefold() == row[field].casefold()
            )
    time.sleep(4)
n = len(rows) - sum(errors.values())
scores = {k: round(100 * hits[k] / n, 2) for k in fields} if n else {}
save(
    "extraction",
    dict(
        dataset="DEMO typed text only, no speech",
        model=MODEL,
        attempts=len(rows),
        responses=n,
        errors=errors,
        accuracy_percent=scores,
        overall_percent=round(100 * sum(hits.values()) / (len(fields) * n), 2)
        if n
        else None,
    ),
    scores,
    "Sarvam · Typed field accuracy (%) · valid responses only",
)
