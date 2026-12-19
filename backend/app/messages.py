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
        "Claim recorded. Send three original JPEG files without compression, one at a time. Keep GPS and capture time.",
        "दावा दर्ज हुआ। GPS और कैप्चर समय वाली तीन मूल JPEG फ़ाइलें बिना कम्प्रेशन के एक-एक करके भेजें।",
        "క్లెయిమ్ నమోదైంది. GPS, క్యాప్చర్ సమయం ఉన్న మూడు అసలు JPEG ఫైల్‌లను కంప్రెషన్ లేకుండా ఒక్కొక్కటిగా పంపండి.",
    ),
    "invalid": (
        "Send one voice note or original JPEG file, up to 8 MB. Text help for instructions.",
        "एक वॉइस नोट या मूल JPEG फ़ाइल भेजें, अधिकतम 8 MB। मदद के लिए help लिखें।",
        "ఒక వాయిస్ నోట్ లేదా అసలు JPEG ఫైల్ పంపండి. గరిష్ఠం 8 MB. సహాయం కోసం help పంపండి.",
    ),
    "language": (
        "Choose your language:",
        "अपनी भाषा चुनें:",
        "మీ భాషను ఎంచుకోండి:",
    ),
    "start": (
        "Send a voice note about crop damage in English, Hindi or Telugu. Include crop, cause, date, acres, village and survey number. Send status to track or login for a private link.",
        "फसल, कारण, तारीख, एकड़, गाँव और सर्वे नंबर का वॉइस नोट भेजें। स्थिति के लिए status या निजी लिंक के लिए login लिखें।",
        "పంట, కారణం, తేదీ, ఎకరాలు, గ్రామం, సర్వే నంబర్ వాయిస్ నోట్‌లో చెప్పండి. స్థితికి status లేదా వ్యక్తిగత లింకుకు login పంపండి.",
    ),
    "privateLink": (
        "Private sign-in link. Open once within 10 minutes. Do not share.",
        "निजी प्रवेश लिंक। 10 मिनट में एक बार खोलें। साझा न करें।",
        "వ్యక్తిగత ప్రవేశ లింక్. 10 నిమిషాల్లో ఒకసారి తెరవండి. ఎవరికీ పంపవద్దు.",
    ),
    "linked": (
        "Account linked. Send a voice note to begin.",
        "खाता जुड़ गया। वॉइस नोट भेजें।",
        "ఖాతా జత అయింది. వాయిస్ నోట్ పంపండి.",
    ),
    "linkedElsewhere": (
        "Already linked. Send login to access your chat claims.",
        "खाता पहले से जुड़ा है। अपने दावे देखने के लिए login भेजें।",
        "ఇప్పటికే జత అయింది. క్లెయిమ్‌ల కోసం login పంపండి.",
    ),
    "badCode": (
        "Link expired. Reopen the portal to connect.",
        "लिंक समाप्त। पोर्टल फिर खोलें।",
        "లింక్ గడువు ముగిసింది. పోర్టల్ మళ్లీ తెరవండి.",
    ),
    "noPending": (
        "No matching claim needs photos. Send status to check your claims.",
        "फ़ोटो के लिए कोई मेल खाता दावा नहीं मिला। status भेजें।",
        "ఫోటోలు అవసరమైన క్లెయిమ్ లేదు. status పంపండి.",
    ),
    "pickClaim": (
        "Choose a claim first. Send photos followed by its ID, then send the pictures.",
        "पहले photos और दावा संख्या भेजें। फिर फ़ोटो भेजें।",
        "ముందు photos అని రాసి క్లెయిమ్ ఐడీ పంపండి. తరువాత ఫోటోలు పంపండి.",
    ),
    "needOriginal": (
        "This photo needs a fresh location and an original JPEG. In Telegram, share your live location pin first, then send the photo as a File, or open the link for live camera capture.",
        "इस फ़ोटो के लिए ताज़ा लोकेशन और मूल JPEG चाहिए। Telegram में पहले अपनी लाइव लोकेशन पिन भेजें, फिर फ़ोटो को File के रूप में भेजें, या लाइव कैमरा कैप्चर के लिए लिंक खोलें।",
        "ఈ ఫోటోకు తాజా లొకేషన్ మరియు అసలు JPEG కావాలి. Telegramలో ముందుగా మీ లైవ్ లొకేషన్ పిన్ పంపి, ఫోటోను Fileగా పంపండి, లేదా లైవ్ కెమెరా క్యాప్చర్ కోసం లింక్ తెరవండి.",
    ),
    "locationSaved": (
        "Location saved for 30 minutes. Send photos <claim ID> if needed, then send three original JPEG photos one by one as File.",
        "लोकेशन 30 मिनट के लिए सेव हुई। ज़रूरत हो तो photos <दावा संख्या> भेजें, फिर तीन मूल JPEG फ़ोटो File के रूप में एक-एक करके भेजें।",
        "లొకేషన్ 30 నిమిషాలకు సేవ్ అయింది. అవసరమైతే photos <క్లెయిమ్ ఐడీ> పంపి, మూడు అసలు JPEG ఫోటోలను Fileగా ఒక్కొక్కటిగా పంపండి.",
    ),
    "tooLarge": (
        "Use JPEGs under 8 MB.",
        "8 MB से छोटी JPEG भेजें।",
        "8 MB కంటే చిన్న JPEG పంపండి.",
    ),
    "selected": (
        "Claim selected for 30 minutes. Send original JPEGs one by one.",
        "दावा 30 मिनट के लिए चुना गया। मूल JPEG एक-एक करके भेजें।",
        "30 నిమిషాల పాటు ఈ క్లెయిమ్ ఎంచుకున్నారు. అసలు JPEGలు ఒక్కొక్కటిగా పంపండి.",
    ),
    "different": (
        "You sent that file already. Send a different original.",
        "यह फ़ोटो पहले ही मिली। दूसरी भेजें।",
        "ఈ ఫోటో ఇప్పటికే వచ్చింది. ఇంకొకటి పంపండి.",
    ),
    "nextPhoto": (
        "Photo saved. Send the next original.",
        "फ़ोटो मिली। अगली भेजें।",
        "ఫోటో అందింది. తదుపరి ఫోటో పంపండి.",
    ),
    "retryThird": (
        "Weather unavailable. Please resend the third photo later.",
        "मौसम उपलब्ध नहीं। तीसरी फ़ोटो बाद में फिर भेजें।",
        "వాతావరణ సమాచారం రాలేదు. మూడవ ఫోటో తరువాత పంపండి.",
    ),
    "flag": (
        "Photos received. Officer review needed.",
        "फ़ोटो मिलीं। अधिकारी की समीक्षा ज़रूरी है।",
        "ఫోటోలు అందాయి. అధికారి సమీక్ష అవసరం.",
    ),
    "pass": (
        "Photo checks passed. Track your claim with the command below.",
        "फ़ोटो की जाँच सफल रही। नीचे दिए संदेश से स्थिति देखें।",
        "ఫోటోల తనిఖీ పూర్తయింది. కింది సందేశంతో స్థితి చూడండి.",
    ),
    "retry": (
        "Could not process your message. Please try again.",
        "संदेश समझ नहीं आया। फिर भेजें।",
        "సందేశం అర్థం కాలేదు. మళ్లీ పంపండి.",
    ),
}


def message(key: str, language: Language) -> str:
    return PROMPTS[key][("en", "hi", "te").index(language)]
