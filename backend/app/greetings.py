from pathlib import Path
from tempfile import TemporaryDirectory

from .speech import speak

INTRO = {
    "en": "Welcome to KisanVaani! Please choose your language.",
    "hi": "किसान वाणी में आपका स्वागत है। अपनी भाषा चुनें।",
    "te": "కిసాన్ వాణికి స్వాగతం! మీ భాషను ఎంచుకోండి.",
}

LOCATION = {
    "en": "At your farm? Tap the button below to share your location.",
    "hi": "खेत पर हैं? नीचे का बटन दबाकर अपनी लोकेशन भेजें।",
    "te": "పొలం దగ్గర ఉన్నారా? కింద బటన్ నొక్కి మీ లొకేషన్ పంపండి.",
}

SUPPORT = {
    "en": "I can help with crop damage or government schemes. Tell me what you need in a voice message or tap a button below.",
    "hi": "फसल का नुकसान बताना है या सरकारी योजनाओं के बारे में पूछना है? बोलकर बताइए या नीचे का बटन दबाइए।",
    "te": "పంట నష్టం గురించి చెప్పాలా? ప్రభుత్వ పథకాల గురించి తెలుసుకోవాలా? వాయిస్ మెసేజ్ పంపండి లేదా కింద బటన్ నొక్కండి.",
}

GREETINGS = {
    "en": "Welcome to KisanVaani! If you're at your farm, tap the location button to share where you are. I'll save your state and use this pin for farm photos for 30 minutes. You can also send me a voice note.",
    "te": "కిసాన్ వాణికి స్వాగతం! మీరు పొలం దగ్గర ఉంటే, కింద ఉన్న బటన్ నొక్కి మీ లొకేషన్ పంపండి. మీ రాష్ట్రాన్ని గుర్తుంచుకుంటాను. అరగంట పాటు మీ పొలం ఫోటోలకు ఈ లొకేషన్ వాడతాను. మీరు వాయిస్ మెసేజ్ కూడా పంపొచ్చు.",
    "hi": "किसान वाणी में आपका स्वागत है! अगर आप खेत पर हैं, तो नीचे का बटन दबाकर अपनी लोकेशन भेजें। मैं आपका राज्य याद रखूँगी और आधे घंटे तक खेत की तस्वीरों के लिए इस लोकेशन का इस्तेमाल करूँगी। आप वॉइस नोट भी भेज सकते हैं।",
}


def audio_path(lang):
    return Path(__file__).with_name(f"welcome_{lang}.mp3")


def build_intro():
    with TemporaryDirectory() as folder:
        parts = []
        for lang, line in INTRO.items():
            path = Path(folder) / f"{lang}.mp3"
            speak(line, lang, path)
            parts.append(path.read_bytes())
        # Edge TTS returns matching raw MPEG audio frames for all three voices.
        audio_path("intro").write_bytes(b"".join(parts))


def build_prompts():
    for prefix, lines in (("location", LOCATION), ("support", SUPPORT)):
        for lang, line in lines.items():
            speak(line, lang, audio_path(f"{prefix}_{lang}"))


if __name__ == "__main__":
    build_prompts()
    build_intro()
    for language, greeting in GREETINGS.items():
        speak(greeting, language, audio_path(language))
