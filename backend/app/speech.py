from pathlib import Path
from typing import Literal

import edge_tts

Language = Literal["te", "hi", "en"]
VOICES = {
    "te": "te-IN-ShrutiNeural",
    "hi": "hi-IN-SwaraNeural",
    "en": "en-IN-NeerjaNeural",
}


def speak(text: str, language: Language, path: Path) -> None:
    edge_tts.Communicate(text, VOICES[language]).save_sync(str(path))
    if path.stat().st_size < 100:
        raise ValueError("Incomplete speech audio")
