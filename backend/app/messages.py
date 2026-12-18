from .speech import Language

PROMPTS = {
    "crop": ("Which crop was damaged?", "किस फसल को नुकसान हुआ?", "ఏ పంటకు నష్టం జరిగింది?"),
    "damage_type": (
        "What caused the damage?",
        "नुकसान का कारण क्या था?",
        "నష్టానికి కారణం ఏమిటి?",
    ),
    "loss_date": (
        "On which date did it happen?",
        "नुकसान किस तारीख को हुआ?",
        "ఏ తేదీన నష్టం జరిగింది?",
    ),
    "area_acres": (
        "How many acres were affected?",
        "कितने एकड़ का नुकसान हुआ?",
        "ఎన్ని ఎకరాలకు నష్టం జరిగింది?",
    ),
    "village": ("Which village is the farm in?", "खेत किस गाँव में है?", "పొలం ఏ గ్రామంలో ఉంది?"),
    "survey_no": ("What is the survey number?", "सर्वे नंबर क्या है?", "సర్వే నంబర్ ఏమిటి?"),
    "complete": (
        "Claim recorded. Upload three original photos on the website.",
        "दावा दर्ज हुआ। वेबसाइट पर तीन मूल फ़ोटो अपलोड करें।",
        "క్లెయిమ్ నమోదైంది. వెబ్‌సైట్‌లో మూడు అసలు ఫోటోలు అప్‌లోడ్ చేయండి.",
    ),
    "invalid": (
        "Send one voice note up to 8 MB. Upload photos only on the website.",
        "8 एमबी तक का एक वॉइस नोट भेजें। फ़ोटो केवल वेबसाइट पर भेजें।",
        "8 ఎంబీ లోపు ఒక వాయిస్ నోట్ పంపండి. ఫోటోలు వెబ్‌సైట్‌లో మాత్రమే పంపండి.",
    ),
    "retry": (
        "Could not process your message. Please try again.",
        "संदेश समझ नहीं आया। फिर भेजें।",
        "సందేశం అర్థం కాలేదు. మళ్లీ పంపండి.",
    ),
}


def message(key: str, language: Language) -> str:
    return PROMPTS[key][("en", "hi", "te").index(language)]
