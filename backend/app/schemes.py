"""State-specific discovery links. No farmer coordinates leave the service."""

import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from sqlalchemy.orm import Session

from . import government, myscheme, scheme_history
from .db import FarmerState, User
from .groq import IST
from .speech import Language
from .states import boundaries, state_at
from .telegram_ui import GUIDE_ACTION, Keyboard, choices, say

LINKS = json.loads(
    Path(__file__).with_name("scheme_links.json").read_text(encoding="utf8")
)
STATES = tuple(sorted(LINKS))
PAGE_SIZE = 6
GUIDES = json.loads(
    Path(__file__).with_name("scheme_guides.json").read_text(encoding="utf8")
)
TOPICS = ("benefits", "who", "docs", "apply")


def tr(values: list[str], lang: Language) -> str:
    return values[("en", "hi", "te").index(lang)]


def catalog(state: str):
    local_url = LINKS[state][1]
    cards = GUIDES["cards"]
    entries = {}
    if state == "Andhra Pradesh":
        entries["ap"] = (cards["ap"], local_url)
    elif state == "Telangana":
        entries["ts"] = (
            cards["ts"],
            "https://suryapet.telangana.gov.in/scheme/rythu-bharosa/",
        )
        entries["bima"] = (
            cards["bima"],
            "https://suryapet.telangana.gov.in/agriculture-2/",
        )
    else:
        regional = GUIDES["regional"][state]
        guide = GUIDES["groups"][regional["group"]] | regional
        entries[f"r{STATES.index(state)}"] = (guide, local_url)
    entries["kisan"] = (cards["kisan"], "https://www.pmkisan.gov.in/")
    entries["crop"] = (cards["crop"], "https://www.pmfby.gov.in/")
    return entries


def state_picker(lang: Language, page: int = 0) -> tuple[str, Keyboard]:
    start = page * PAGE_SIZE
    rows = [
        [(tr(GUIDES["names"][name], lang), f"state:{idx}")]
        for idx, name in enumerate(STATES[start : start + PAGE_SIZE], start)
    ]
    nav = []
    if page:
        nav.append(("‹", f"states:{page - 1}"))
    nav.append((say("menu", lang), "act:menu"))
    if start + PAGE_SIZE < len(STATES):
        nav.append(("›", f"states:{page + 1}"))
    return say("choose_state", lang), rows + [nav]


def timestamp(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(IST).strftime("%d-%m-%Y %H:%M IST")


def public_listing(state: str, lang: Language):
    cache = government.read_cache()
    items = []
    for key, (card, source) in catalog(state).items():
        fields = government.lookup(key, lang, cache)
        latest = next(iter(fields.values()), {})
        items.append(
            {
                "id": key,
                "title": tr(card["title"], lang),
                "mode": latest.get("mode", "saved_guide"),
                "checked_at": latest.get("checked_at"),
                "source": latest.get("source", source),
                "updated_sections": list(fields),
            }
        )
    return items


def scheme_menu(
    state: str, lang: Language, *, offline: bool = False
) -> tuple[str, Keyboard]:
    state_name = tr(GUIDES["names"][state], lang)
    live = {} if offline else myscheme.listing(state, lang)
    if live:
        rows = [
            [(item["title"][:95], f"guide:{key}:benefits")]
            for key, item in live.items()
        ]
        rows += choices(lang, "guides")
        status = (
            say("fetched", lang)
            + " "
            + timestamp(next(iter(live.values()))["checked_at"])
        )
        if lang == "te":
            status += " · " + say("translated", lang)
    else:
        items = public_listing(state, lang)
        rows = [
            [
                (
                    ("🔄 " if item["mode"] == "government" else "") + item["title"],
                    f"guide:{item['id']}:benefits",
                )
            ]
            for item in items
        ]
        status = say("saved_list" if offline else "no_feed", lang)
        if any(item["mode"] == "government" for item in items):
            status = say("daily", lang)
        if offline:
            rows += choices(lang, "schemes")
    directory = "https://www.myscheme.gov.in/search/state/" + quote(state)
    rows += choices(lang, "latest", "alerts")
    rows += [[(say("directory", lang), directory)]] + choices(lang, "states", "menu")
    return (
        f"🌾 {state_name}\n\n{say('check_scheme', lang)}\n\n{status}\n\n{say('voice_tip', lang)}",
        rows,
    )


def scheme_data(state: str, lang: Language, key: str) -> dict:
    if key.startswith("m"):
        item = myscheme.listing(state, lang).get(key)
        if not item:
            raise KeyError(key)
        result = myscheme.details(item["slug"], lang)
        source = "https://www.myscheme.gov.in/schemes/" + item["slug"]
        sections = {}
        for topic in TOPICS:
            text = result["text"].get(topic) if result else None
            sections[topic] = {
                "text": text or say("unavailable", lang),
                "mode": "fetched" if text else "unavailable",
                "checked_at": result["checked_at"] if text else None,
            }
        title = item["title"]
    else:
        card, source = catalog(state)[key]
        title = tr(card["title"], lang)
        sections = {
            topic: {
                "text": tr(card[topic], lang),
                "mode": "saved_guide",
                "checked_at": None,
            }
            for topic in TOPICS
        }
    if not key.startswith("m"):
        sections.update(government.lookup(key, lang))
    for section in sections.values():
        section.setdefault("source", source)
    return {
        "state": state,
        "language": lang,
        "id": key,
        "title": title,
        "source": source,
        "sections": sections,
    }


def pages(text: str) -> list[str]:
    parts = []
    while len(text) > 2300:
        cut = text.rfind(" ", 1500, 2300)
        if cut < 0:
            cut = 2300
        parts.append(text[:cut])
        text = text[cut:].lstrip()
    return parts + [text]


def guide_page(
    state: str, lang: Language, key: str, topic: str, page: int = 0, *, concise=False
) -> tuple[str, Keyboard]:
    if topic not in TOPICS:
        return scheme_menu(state, lang)
    try:
        data = scheme_data(state, lang, key)
    except KeyError:
        body, rows = scheme_menu(state, lang)
        return say("expired_guide", lang) + "\n" + body, rows
    location = tr(GUIDES["names"][state], lang)
    section = data["sections"][topic]
    parts = pages(section["text"])
    page = min(page, len(parts) - 1)
    body = f"🌾 {data['title']} · {location}\n\n{say(topic, lang)}\n{parts[page]}"
    if topic == "docs":
        body += "\n\n" + say("private_docs", lang)
    elif key.startswith("r") or topic == "apply":
        body += "\n\n" + say("verify_rules", lang)
    if section["mode"] != "unavailable" and (
        not concise or section["mode"] in ("previous", "saved_guide")
    ):
        body += "\n\n" + say(section["mode"], lang)
    if section["checked_at"]:
        body += " " + timestamp(section["checked_at"])
        if section.get("translated") or (lang == "te" and section["mode"] == "fetched"):
            body += " · " + say("translated", lang)
    actions = [
        (("✓ " if item == topic else "") + say(item, lang), f"guide:{key}:{item}")
        for item in TOPICS
    ]
    rows = [actions[:2], actions[2:]]
    if len(parts) > 1:
        body += f" · {page + 1}/{len(parts)}"
        rows.insert(
            0,
            [
                (arrow, f"guide:{key}:{topic}:{target}")
                for arrow, target in [("‹", page - 1), ("›", page + 1)]
                if 0 <= target < len(parts)
            ],
        )
    rows += [[(say("official", lang), section["source"])]] + choices(
        lang, "schemes", "menu"
    )
    return body, rows


def save_state(db: Session, user: User, state: str) -> None:
    if state not in boundaries() or state not in LINKS:
        raise ValueError("Unknown state")
    db.merge(FarmerState(farmer_id=user.id, state=state))


def show_menu(db, user, state, lang, *, offline=False):
    body, rows = scheme_menu(state, lang, offline=offline)
    items = [
        {"id": value.split(":")[1], "title": label.removeprefix("🔄 ")}
        for row in rows
        for label, value in row
        if value.startswith("guide:")
    ]
    scheme_history.append(db, user.id, state, listing=items)
    if items:
        numbered = "\n".join(
            f"{i}. {entry['title']}" for i, entry in enumerate(items, 1)
        )
        body = body.replace("\n\n", "\n\n" + numbered + "\n\n", 1)
    return body, rows


def locate(
    db: Session, user: User, lat: float, lon: float, lang: Language
) -> tuple[str, Keyboard]:
    state = state_at(lat, lon)
    if not state:
        return state_picker(lang)
    save_state(db, user, state)
    return show_menu(db, user, state, lang)


def schemes(
    db: Session, user: User, lang: Language, text: str, *, concise=False
) -> tuple[str, Keyboard]:
    if match := re.fullmatch(r"state:([0-9]{1,2})", text):
        idx = int(match[1])
        if idx < len(STATES):
            save_state(db, user, STATES[idx])
            return show_menu(db, user, STATES[idx], lang)
        return state_picker(lang)
    if match := re.fullmatch(r"states(?::([0-9]))?", text):
        page = int(match[1] or 0)
        return state_picker(lang, page if page * PAGE_SIZE < len(STATES) else 0)
    saved = db.get(FarmerState, user.id)
    if saved and saved.state in LINKS:
        if match := GUIDE_ACTION.fullmatch(text):
            page = guide_page(
                saved.state,
                lang,
                match[1],
                match[2],
                int(match[3] or 0),
                concise=concise,
            )
            if match[1] in catalog(saved.state):
                scheme_history.append(
                    db,
                    user.id,
                    saved.state,
                    scheme=match[1],
                    topic=match[2],
                    reply=page[0],
                )
            return page
        return show_menu(db, user, saved.state, lang, offline=text == "guides")
    return say("intro", lang), choices(lang, "states", "menu")
