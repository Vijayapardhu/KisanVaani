"""Route spoken scheme questions before claim extraction. Never persist voice text."""

import re
import unicodedata
from datetime import timedelta

from .alerts import bind_message, headline, notice_details, recent
from .db import Announcement, FarmerState, SchemeMessage, SchemeTopic
from .discovery import now
from .schemes import GUIDES, LINKS, catalog, guide_page, scheme_data, tr
from .telegram_ui import choices, say

SCHEME = r"\bschemes?\b|\byoj[a]?na|subsid|padhak|pathak|योजना|स्कीम|सब्सिडी|पथक|ప[థద]క|స్కీ[మ్]|సబ్సిడ"
NEWS = r"\b(?:latest|new|recent|updates?|news|announcements?|kotha|kotta|nayi)\b|what.?s new|नई|नयी|नया|नए|ताज़ा|खबर|अपडेट|కొత్త|తాజా|వార్త|అప్‌డేట్|అప్డేట్|లేటెస్ట్"
QUESTION = r"how|what|which|tell me|about|details|information|क्या|बताइ|बताओ|कैसे|जानकारी|कौन|ఎలా|ఏమి|ఏమిటి|చెప్ప|గురించి|వివర|సమాచార"
LOSS = r"\b(?:damag\w*|lost|loss|destroyed|flood\w*|acres?|survey number|claim)\b|नुकसान|क्षति|एकड़|बर्बाद|నష్ట|మునిగ|ఎకర|దెబ్బతిన|క్లెయిమ్"
TOPICS = {
    "docs": r"documents?|papers?|proofs?|certificates?|दस्तावेज|कागज|कागज़|పత్రా|పత్రం|పత్రల|డాకుమెం|డాక్యుమెం|కాగిత",
    "apply": r"\bapply|application|register|enrol|sign up|where (do|can)|procedure|process|आवेदन|अप्लाई|पंजीकरण|कहाँ|कैसे मिले|దర[ఖక]ా[సశ]|అప్లై|అప్లయ్|అప్లి|నమోదు|ఎక్కడ|విధానం|[ఎయ]లా పొంద|[ఎయ]లా చేయ",
    "who": r"eligib|qualif|who can|who gets|tenant|can i get|पात्र|योग्य|किसको|कौन ले|मुझे मिले|అర్హ|అరహ|అర్హత|ఎవరికి|ఎవరు|వర్తి|కౌలు|నాకు వస్తు|నాకు దొరు|ఎవరెవ",
    "benefits": r"benefit|how much|amount|money|payment|फाय|लाभ|कितन|पैस|లాభ|ప్రయోజన|[ఎయ]ంత|డబ్బు|సాయం|సహాయం",
}
ALIASES = {
    "kisan": (
        "pm kisan",
        "pm किसान",
        "pm కిసాన్",
        "पी एम किसान",
        "పీ ఎం కిసాన్",
        "सम्मान निधि",
        "samman nidhi",
        "సమ్మాన్ నిధి",
    ),
    "crop": (
        "pmfby",
        "fasal bima",
        "fasal beema",
        "crop insurance",
        "फसल बीमा",
        "పంట బీమా",
        "పంట భీమా",
    ),
    "ts": (
        "raitu bharosa",
        "raithu bharosa",
        "rythu bharosa",
        "రైతు భరోసా",
        "రైతు భరోస",
        "रैतु भरोसा",
    ),
    "ap": (
        "annadata sukhibhava",
        "annadatha",
        "అన్నదాత",
        "అన్నదాతా",
        "సుఖీభవ",
        "सुखीभव",
        "अन्नदाता",
    ),
    "bima": ("rythu bima", "rythu beema", "రైతు బీమా", "రైతు భీమా"),
}


def compact(text):
    return "".join(c for c in text.casefold() if unicodedata.category(c)[0] in "LMN")


def named(text, cards):
    query = compact(text)
    names = [
        (compact(name), key) for key, variants in ALIASES.items() for name in variants
    ]
    for key, (card, _) in cards.items():
        for title in card["title"]:
            names.extend(
                (compact(part), key)
                for part in title.split("·")
                if len(part.strip()) >= 5
            )
    return next(
        (
            key
            for name, key in sorted(names, key=lambda x: -len(x[0]))
            if name and name in query
        ),
        None,
    )


def remember(db, user, state, key, topic=None):
    db.merge(
        SchemeTopic(
            farmer_id=user.id,
            state=state,
            scheme=key,
            last_topic=topic,
            expires=now() + timedelta(minutes=15),
        )
    )


def reply_context(db, user, incoming, read_old_voice):
    if not incoming.reply_id:
        return None
    mapped = db.get(SchemeMessage, (user.id, incoming.reply_id))
    if mapped:
        return mapped.state, mapped.scheme
    # Earlier releases sent alerts without storing Telegram's outgoing IDs.
    original = incoming.reply_text
    if incoming.reply_voice:
        original = read_old_voice()
    elif not original.startswith(("🌾", "🧪")):
        return None
    saved = db.get(FarmerState, user.id)
    state = saved.state if saved else None
    key = named(original, catalog(state) if state in LINKS else {})
    if key:
        bind_message(db, user.id, incoming.reply_id, state or "*", key)
    return state, key


def answer(db, user, lang, text, context=None):
    q = text.casefold().strip()
    saved = db.get(FarmerState, user.id)
    state = saved.state if saved and saved.state in LINKS else None
    if context and context[0] in LINKS:
        state = context[0]
    cards = catalog(state) if state else {}
    key = named(q, cards)
    topic = next((k for k, pattern in TOPICS.items() if re.search(pattern, q)), None)
    news = re.search(NEWS, q)
    general = re.search(SCHEME, q)
    question = re.search(QUESTION, q)
    if (
        not context
        and re.search(LOSS, q)
        and not (key and (topic or question) or general and question)
    ):
        return None
    previous = db.get(SchemeTopic, user.id)
    if context:
        key = context[1] or key
        if not key:
            return (
                say("voice_choose", lang),
                choices(lang, "schemes", "report"),
                say("voice_choose", lang),
            )
    elif (
        not key
        and not news
        and (topic or question or general)
        and previous
        and previous.state == state
        and previous.expires > now()
    ):
        key = previous.scheme
    if (
        context
        and key
        and not topic
        and not re.search(
            r"about|explain|details|overview|tell me more|जानकारी|बारे|గురించి|వివర|పథకం ఏమి",
            q,
        )
    ):
        remember(db, user, state or "*", key)
        title = say("voice_topic", lang)
        rows = choices(lang, "schemes", "menu")
        if key in cards:
            title = tr(cards[key][0]["title"], lang) + ". " + title
            rows = guide_page(state, lang, key, "benefits")[1]
        elif key.startswith("notice:"):
            notice = db.get(Announcement, key[7:])
            if notice:
                title = headline(notice, lang) + ". " + title
                rows = [[(say("official", lang), notice.url)]] + rows
        return title, rows, title
    if key and key.startswith("notice:"):
        notice = db.get(Announcement, key[7:])
        if notice and notice.state in ("*", state):
            remember(db, user, state or "*", key)
            body = headline(notice, lang) + "\n\n" + notice_details(notice, lang, topic)
            return (
                body,
                [[(say("official", lang), notice.url)]] + choices(lang, "schemes"),
                body,
            )
        return (
            say("voice_choose", lang),
            choices(lang, "schemes"),
            say("voice_choose", lang),
        )
    if not (
        key
        or general
        or (topic and question and not re.search(LOSS, q))
        or (
            news and (question or re.search(r"farm|किसान|రైతు|updates?|news|వార్త|खबर", q))
        )
    ):
        return None
    if not state:
        return say("intro", lang), choices(lang, "states", "menu"), say("intro", lang)
    place = tr(GUIDES["names"][state], lang)
    if key and key not in cards:
        return (
            say("voice_choose", lang),
            choices(lang, "states", "schemes"),
            say("voice_choose", lang),
        )
    if not key and news:
        items = recent(db, state, lang)
        if items:
            item = items[0]
            remember(db, user, state, "notice:" + item["id"])
            area = say("national", lang) if item["state"] == "*" else place
            body = say("announcement", lang).format(state=area, title=item["title"])
            rows = [[(say("official", lang), item["source"])]] + choices(
                lang, "latest", "alerts", "schemes"
            )
            return body, rows, body
    if not key and topic and not news:
        rows = [
            [(tr(card["title"], lang), f"guide:{slug}:{topic}")]
            for slug, (card, _) in cards.items()
        ]
        return say("voice_choose", lang), rows, say("voice_choose", lang)
    intro = ""
    if not key:
        key = next(iter(cards))
        intro = (
            (say("empty_news", lang) + " " if news else "")
            + say("voice_existing", lang).format(state=place)
            + "\n\n"
        )
    topic = topic or "benefits"
    remember(db, user, state, key)
    body, rows = guide_page(state, lang, key, topic)
    data = scheme_data(state, lang, key)
    section = data["sections"][topic]
    spoken = intro + data["title"] + ". " + section["text"]
    if section["mode"] != "government":
        spoken += " " + say(section["mode"], lang)
    if topic == "docs":
        spoken += " " + say("private_docs", lang)
    return intro + body, rows, spoken
