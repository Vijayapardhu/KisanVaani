import os
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI

root = Path(__file__).resolve().parent
load_dotenv(root / ".env")
client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"])
with (root / "backend/app/welcome_te.mp3").open("rb") as audio:
    result = client.speech_to_text.transcribe(
        file=audio, model="saaras:v4", mode="transcribe", language_code="te-IN"
    )
print(result.transcript)
