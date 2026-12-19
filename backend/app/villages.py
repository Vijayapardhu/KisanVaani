"""Offline suggestions from GeoNames India (CC BY). A pin is never a confirmed village."""

import gzip
import json
import math
import re
import secrets
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from .telegram_ui import say


@lru_cache(maxsize=1)
def cells():
    index = {}
    with (
        gzip.open(Path(__file__).with_name("india_places.tsv.gz"), "rb") as places,
        gzip.open(Path(__file__).with_name("india_labels.tsv.gz"), "rb") as labels,
    ):
        for line, local in zip(places, labels, strict=True):
            lat, lon, _ = line.split(b"\t", 2)
            index.setdefault((int(lat) // 1000, int(lon) // 1000), []).append(
                line.rstrip(b"\n") + b"\t" + local.rstrip(b"\n")
            )
    return index


def nearby_places(lat, lon, lang):
    """Rank unique populated places within 5 km. Cells span roughly 10 km."""
    result = {}
    x, y = math.floor(lat * 10), math.floor(lon * 10)
    scale = math.cos(math.radians(lat))
    index = cells()
    for i in range(x - 1, x + 2):
        for j in range(y - 1, y + 2):
            for row in index.get((i, j), ()):
                a, b, name, te, hi = row.decode().split("\t")
                label = {"en": name, "te": te, "hi": hi}[lang]
                distance = 111.2 * math.hypot(
                    int(a) / 10000 - lat, (int(b) / 10000 - lon) * scale
                )
                if (
                    distance <= 5
                    and label
                    and (label not in result or distance < result[label][0])
                ):
                    result[label] = (distance, name)
    return [(result[label][1], label) for label in sorted(result, key=result.get)[:3]]


def nearby(lat, lon):
    return [name for name, _ in nearby_places(lat, lon, "en")]


def location_button(lang):
    return [[(say("share_farm", lang), "request_location")]]


def suggest(draft, lat, lon, lang):
    state = json.loads(draft.draft_json)
    state.pop("village_options", None)
    try:
        places = nearby_places(lat, lon, lang)
    except (OSError, ValueError):
        places = []
    if not places:
        draft.draft_json = json.dumps(state)
        return say("village_manual", lang), None
    token = secrets.token_hex(6)
    state["village_options"] = {
        "names": [name for name, _ in places],
        "labels": [label for _, label in places],
        "language": lang,
        "token": token,
        "expires": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
    }
    draft.draft_json = json.dumps(state)
    rows = [[(label, f"village:{token}:{i}")] for i, (_, label) in enumerate(places)]
    rows.append([(say("different_village", lang), f"village:{token}:other")])
    return say("confirm_village", lang), rows


def selection(draft, text):
    if not draft or draft.pending_field != "village":
        return None
    options = json.loads(draft.draft_json).get("village_options")
    if not options or datetime.fromisoformat(options["expires"]) <= datetime.now(UTC):
        return None
    match = re.fullmatch(r"village:([a-f0-9]{12}):([0-2])", text)
    if match and options["token"] == match[1] and int(match[2]) < len(options["names"]):
        return options["names"][int(match[2])]
    words = text.casefold().strip(" .!।?")
    short = re.sub(
        r"^(?:my village is|our village is|మా ఊరు|మా ఊరి పేరు|మా గ్రామం పేరు|మా గ్రామం|मेरे गाँव का नाम|मेरा गाँव|मेरा गांव)\s+",
        "",
        words,
    )
    short = re.sub(r"\s+(?:village|గ్రామం|गाँव|गांव|है)$", "", short)
    return next(
        (
            name
            for name, label in zip(
                options["names"], options.get("labels", options["names"]), strict=True
            )
            if {words, short} & {name.casefold(), label.casefold()}
        ),
        None,
    )


def display_name(draft, chosen, lang):
    options = json.loads(draft.draft_json).get("village_options", {})
    if options.get("language") == lang and chosen in options.get("names", []):
        return options["labels"][options["names"].index(chosen)]
    return chosen if lang == "en" else None
