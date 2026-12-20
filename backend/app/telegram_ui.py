"""Telegram copy and the allowlist for inline keyboard actions."""

import re

from .speech import Language

GUIDE_ACTION = re.compile(
    r"guide:(kisan|crop|ap|ts|bima|r[0-9]{1,2}|m[a-f0-9]{12}):(benefits|who|docs|apply)(?::([0-9]{1,3}))?"
)

Keyboard = list[list[tuple[str, str]]]

COPY = {
    "profile": ("Farmer details", "किसान का विवरण", "రైతు వివరాలు"),
    "share_contact": ("Share my contact", "अपना संपर्क भेजें", "నా వివరాలు పంపు"),
    "contact_prompt": (
        "Share your name and mobile number so the reviewing officer can contact you. Tap below or type /profile followed by your full name and number.",
        "अधिकारी आपसे संपर्क कर सकें, इसके लिए अपना नाम और मोबाइल नंबर भेजें। नीचे दबाएँ या /profile के बाद पूरा नाम और नंबर लिखें।",
        "అధికారి మిమ్మల్ని సంప్రదించడానికి మీ పేరు, మొబైల్ నంబర్ పంపండి. కింద నొక్కండి లేదా /profile తర్వాత మీ పూర్తి పేరు, నంబర్ రాయండి.",
    ),
    "mobile_saved": (
        "Mobile number saved. To add your name, send /profile followed by your name and number.",
        "मोबाइल नंबर सहेजा गया। नाम जोड़ने के लिए /profile के बाद नाम और नंबर भेजें।",
        "మొబైల్ నంబర్ నమోదు చేశాను. పేరు జోడించడానికి /profile తర్వాత పేరు, నంబర్ పంపండి.",
    ),
    "contact_saved": (
        "Contact saved. Type /profile to change it.",
        "संपर्क सहेजा गया। बदलने के लिए /profile लिखें।",
        "వివరాలు నమోదు చేశాను. మార్చాలంటే /profile అని పంపండి.",
    ),
    "survey_explain": (
        "The survey number identifies your field in the land records. What number is shown for the damaged plot?",
        "सर्वे या खसरा नंबर ज़मीन के रिकॉर्ड में आपके खेत की पहचान है। जिस खेत को नुकसान हुआ उसका नंबर क्या है?",
        "భూమి పత్రాల్లో మీ పొలాన్ని గుర్తించే సంఖ్యనే సర్వే నంబర్ అంటారు. నష్టపోయిన పొలం సర్వే నంబర్ ఎంత?",
    ),
    "area_updated": (
        "I’ve updated the affected area to {area} acres.",
        "नुकसान का क्षेत्रफल बदलकर {area} एकड़ कर दिया है।",
        "నష్టపోయిన విస్తీర్ణాన్ని {area} ఎకరాలకు మార్చాను.",
    ),
    "village_saved": (
        "I’ve added {village} to your report.",
        "मैंने रिपोर्ट में {village} दर्ज कर लिया है।",
        "మీ నివేదికలో {village} గ్రామాన్ని నమోదు చేశాను.",
    ),
    "share_farm": (
        "📍 Share my current location",
        "📍 मेरी मौजूदा लोकेशन भेजें",
        "📍 నా ప్రస్తుత లొకేషన్ పంపు",
    ),
    "village_hint": (
        "If you’re at the farm, tap the location button. Otherwise, say or type the village name.",
        "खेत पर हैं तो लोकेशन बटन दबाएँ। नहीं तो गाँव का नाम बोलें या लिखें।",
        "పొలంలో ఉంటే లొకేషన్ బటన్ నొక్కండి. లేకపోతే గ్రామం పేరు చెప్పండి లేదా టైప్ చేయండి.",
    ),
    "confirm_village": (
        "Which village is your farm in? Tap a name below or say it aloud.\n\nNearby places from GeoNames.",
        "आपका खेत किस गाँव में है? नीचे नाम चुनें या बोलकर बताएँ।\n\nआसपास के स्थान · GeoNames",
        "మీ పొలం ఏ గ్రామంలో ఉంది? కింద పేరు ఎంచుకోండి లేదా వాయిస్ మెసేజ్ పంపండి.\n\nదగ్గరలోని ఊర్లు · GeoNames",
    ),
    "different_village": ("Another village", "दूसरा गाँव", "వేరే గ్రామం"),
    "village_manual": (
        "Please say or type the village name on your land records.",
        "ज़मीन के कागज़ों में लिखा गाँव बोलें या लिखें।",
        "మీ భూమి పత్రాల్లో ఉన్న గ్రామం పేరు చెప్పండి లేదా టైప్ చేయండి.",
    ),
    "forgotten": (
        "I’ve cleared our recent scheme conversation. Your saved state, alerts and claims are unchanged.",
        "हमारी हाल की योजना बातचीत की याद मिटा दी है। आपका राज्य, सूचनाएँ और दावे वैसे ही हैं।",
        "పథకాల గురించి మనం ఇటీవల మాట్లాడుకున్న విషయాలు మర్చిపోయాను. మీ రాష్ట్రం, అలర్ట్‌లు, క్లెయిమ్‌లు అలాగే ఉన్నాయి.",
    ),
    "which_one": (
        "Which one did you mean? You can just say its name or number.",
        "आप किस योजना की बात कर रहे हैं? उसका नाम या नंबर बता दें।",
        "మీరు ఏ పథకం గురించి అడుగుతున్నారు? పేరు లేదా నంబర్ చెబితే చాలు.",
    ),
    "voice_unknown": (
        "I can’t confirm that from the information I have. Please check the official notice below.",
        "इसकी पुष्टि मेरे पास मौजूद जानकारी से नहीं हो रही है। नीचे दी गई सरकारी सूचना देखिए।",
        "నా దగ్గర ఉన్న వివరాలతో అది కచ్చితంగా చెప్పలేను. కింద ఉన్న అధికారిక ప్రకటన చూడండి.",
    ),
    "voice_topic": (
        "I couldn’t confirm that from the notice. Would you like to hear about benefits, eligibility, documents or how to apply?",
        "सूचना से इस बात की पुष्टि नहीं हुई। लाभ, पात्रता, दस्तावेज़ या आवेदन में से किसके बारे में जानना है?",
        "ప్రకటనలో ఆ విషయం నిర్ధారించలేకపోయాను. ప్రయోజనాలు, అర్హత, పత్రాలు లేదా దరఖాస్తు విధానం గురించి తెలుసుకోవాలా?",
    ),
    "short_notice": (
        "A new farm scheme notice is available.",
        "कृषि योजना की नई सूचना आई है।",
        "వ్యవసాయ పథకం గురించి కొత్త సమాచారం వచ్చింది.",
    ),
    "notice_missing": (
        "Please check the official notice. I couldn’t confirm these details — {fields}.",
        "इन बातों की पुष्टि नहीं हो सकी — {fields}। कृपया आधिकारिक सूचना देखें।",
        "ఈ వివరాలు నిర్ధారించలేకపోయాను — {fields}. దయచేసి అధికారిక ప్రకటన చూడండి.",
    ),
    "notice_only": (
        "I only have the headline so far. Open the official notice below for the details.",
        "अभी मेरे पास सिर्फ़ शीर्षक है। पूरी जानकारी नीचे दी गई आधिकारिक सूचना में देखें।",
        "ప్రస్తుతానికి శీర్షిక మాత్రమే అందుబాటులో ఉంది. వివరాల కోసం కింద ఉన్న అధికారిక ప్రకటన చూడండి.",
    ),
    "voice_tip": (
        "Say or type the name or number. You can ask “Would I qualify?” I remember up to 10 recent exchanges for 24 hours. Use /forget to clear them.",
        "नाम या नंबर बोलें या लिखें। फिर पूछें “क्या मैं पात्र हूँ?” मुझे 24 घंटे तक पिछली 10 बातें याद रहती हैं। उन्हें मिटाने के लिए /forget भेजें।",
        "పేరు లేదా నంబర్ చెప్పండి, లేదా టైప్ చేయండి. తర్వాత “నాకు అర్హత ఉందా?” అని అడగొచ్చు. గత 24 గంటల్లో మనం మాట్లాడుకున్న చివరి 10 విషయాలు గుర్తుంచుకుంటాను. వాటిని మర్చిపోవడానికి /forget పంపండి.",
    ),
    "clarify": (
        "I didn’t quite follow. Could you say that another way?",
        "मुझे आपकी बात पूरी तरह समझ नहीं आई। थोड़ा और बताएँगे?",
        "మీ మాట నాకు సరిగ్గా అర్థం కాలేదు. ఇంకాస్త వివరంగా చెప్తారా?",
    ),
    "price_unavailable": (
        "I don’t have a recent mandi price for that crop yet. Please check with your local mandi.",
        "मैंने उस फसल का हाल का मंडी भाव अभी उपलब्ध नहीं है। कृपया अपने स्थानीय मंडी से पूछें।",
        "ఈ పంటకు روسیه చిన్న మండి ధర నా దగ్గర లేదు. దయచేయి మీ мястоీయ మండిలో అడగండి.",
    ),
    "voice_retry": (
        "I missed that. Could you say it again a little more slowly?",
        "मुझे साफ़ सुनाई नहीं दिया। ज़रा धीरे से फिर बोलेंगे?",
        "నాకు సరిగ్గా వినిపించలేదు. కాస్త నెమ్మదిగా మళ్లీ చెప్తారా?",
    ),
    "voice_existing": (
        "Here’s an existing scheme for {state}.",
        "{state} की एक मौजूदा योजना के बारे में सुनिए।",
        "{state}లో ఇప్పటికే ఉన్న ఒక పథకం గురించి చెబుతాను.",
    ),
    "voice_choose": (
        "Which scheme do you mean? Say its name or choose below.",
        "आप किस योजना के बारे में पूछ रहे हैं? नाम बोलें या नीचे चुनें।",
        "ఏ పథకం గురించి తెలుసుకోవాలి? పేరు చెప్పండి లేదా కింద ఎంచుకోండి.",
    ),
    "alerts": ("🔔 Scheme alerts", "🔔 योजना सूचनाएँ", "🔔 పథకాల సమాచారం"),
    "latest": ("📰 Recent announcements", "📰 हाल की घोषणाएँ", "📰 తాజా ప్రకటనలు"),
    "empty_news": (
        "No new announcements found in the last 30 days.",
        "पिछले 30 दिनों में कोई नई घोषणा नहीं मिली।",
        "గత 30 రోజుల్లో కొత్త ప్రకటనలేవీ కనిపించలేదు.",
    ),
    "subscribe": ("🔔 Turn on alerts", "🔔 सूचनाएँ चालू करें", "🔔 సమాచారం పంపండి"),
    "unsubscribe": ("🔕 Stop alerts", "🔕 सूचनाएँ बंद करें", "🔕 సమాచారం ఆపండి"),
    "alerts_info": (
        "Want updates for {state} and national farm schemes? I’ll keep your encrypted Telegram chat ID until you stop alerts.",
        "{state} और राष्ट्रीय कृषि योजनाओं की खबरें चाहिए? सूचनाएँ बंद करने तक आपकी Telegram चैट आईडी एन्क्रिप्ट करके रखी जाएगी।",
        "{state} రాష్ట్రం, దేశవ్యాప్త వ్యవసాయ పథకాల సమాచారం కావాలా? మీరు ఆపేవరకు మీ Telegram చాట్ ఐడీని ఎన్‌క్రిప్ట్ చేసి ఉంచుతాను.",
    ),
    "alerts_on": (
        "I’ll send new farm scheme notices for {state} and nationwide schemes here. Use /unsubscribe anytime.",
        "{state} और राष्ट्रीय कृषि योजनाओं की नई सूचनाएँ यहीं मिलेंगी। रोकने के लिए /unsubscribe भेजें।",
        "{state} రాష్ట్రం, దేశవ్యాప్త వ్యవసాయ పథకాల కొత్త సమాచారం ఇక్కడ పంపుతాను. ఆపడానికి /unsubscribe పంపండి.",
    ),
    "alerts_off": (
        "Scheme alerts are off.",
        "योजना सूचनाएँ बंद हैं।",
        "పథకాల సమాచారం పంపడం ఆపేశాను.",
    ),
    "national": ("India", "भारत", "భారతదేశం"),
    "announcement": (
        "🌾 New scheme notice · {state}\n\n{title}\n\nCheck the official notice for local coverage and eligibility.",
        "🌾 योजना की नई सूचना · {state}\n\n{title}\n\nक्षेत्र और पात्रता की पुष्टि आधिकारिक सूचना में करें।",
        "🌾 పథకం గురించి కొత్త సమాచారం · {state}\n\n{title}\n\nమీ ప్రాంతానికి వర్తిస్తుందో, అర్హత ఏమిటో అధికారిక ప్రకటనలో చూడండి.",
    ),
    "government": (
        "Government source checked",
        "सरकारी स्रोत जाँचा गया",
        "ప్రభుత్వ మూలం పరిశీలించిన సమయం",
    ),
    "previous": (
        "Older result · last checked",
        "पुरानी जानकारी · अंतिम जाँच",
        "పాత సమాచారం · చివరిసారి పరిశీలించిన సమయం",
    ),
    "daily": (
        "🔄 marks schemes with daily source updates. Check the date in each section.",
        "🔄 वाली योजनाओं के स्रोत रोज़ जाँचे जाते हैं। हर भाग में तारीख देखें।",
        "🔄 ఉన్న పథకాల మూలాలను ప్రతిరోజూ పరిశీలిస్తాం. ప్రతి విభాగంలో తేదీ చూడండి.",
    ),
    "saved_guide": (
        "Saved guide · check current rules",
        "सहेजी जानकारी · मौजूदा नियम जाँचें",
        "సేవ్ చేసిన సమాచారం · తాజా నిబంధనలు చూడండి",
    ),
    "fetched": (
        "myScheme · fetched",
        "myScheme · जानकारी ली गई",
        "myScheme · సమాచారం పొందిన సమయం",
    ),
    "translated": ("Translated", "अनुवाद", "యంత్ర అనువాదం"),
    "unavailable": (
        "This section is unavailable from myScheme. Check the official page.",
        "यह जानकारी अभी myScheme से नहीं मिली। सरकारी पेज देखें।",
        "ఈ వివరాలు ప్రస్తుతం myScheme నుంచి అందలేదు. అధికారిక పేజీ చూడండి.",
    ),
    "no_feed": (
        "No live results available. Showing saved guides.",
        "अभी ताज़ा नतीजे नहीं मिले। सहेजी जानकारी दिखाई गई है।",
        "తాజా ఫలితాలు అందలేదు. సేవ్ చేసిన సమాచారం చూపిస్తున్నాం.",
    ),
    "saved_list": ("Saved guides", "सहेजी जानकारी", "సేవ్ చేసిన సమాచారం"),
    "guides": ("More saved guides", "अन्य सहेजी योजनाएँ", "సేవ్ చేసిన ఇతర పథకాలు"),
    "expired_guide": (
        "That result is no longer listed. Choose a current scheme below.",
        "पुरानी सूची बदल गई है। नीचे से योजना चुनें।",
        "పాత జాబితా మారింది. కింద పథకం ఎంచుకోండి.",
    ),
    "state_saved": (
        "I’ll remember your state for next time. Your field pin is available for photos for 30 minutes.",
        "आपका राज्य याद रखूँगा। खेत की लोकेशन फ़ोटो के लिए 30 मिनट तक उपलब्ध है।",
        "మీ రాష్ట్రాన్ని గుర్తుంచుకుంటాను. ఫోటోల కోసం పొలం లొకేషన్ 30 నిమిషాలు అందుబాటులో ఉంటుంది.",
    ),
    "schemes": ("🌾 Govt schemes", "🌾 सरकारी योजनाएँ", "🌾 ప్రభుత్వ పథకాలు"),
    "states": ("Choose state", "राज्य चुनें", "రాష్ట్రం ఎంచుకోండి"),
    "choose_state": (
        "Which state or union territory is your farm in?",
        "आपका खेत किस राज्य या केंद्र शासित प्रदेश में है?",
        "మీ పొలం ఏ రాష్ట్రం లేదా కేంద్రపాలిత ప్రాంతంలో ఉంది?",
    ),
    "intro": (
        "🌾 Want to see government schemes for your farm? From your field, tap 📎 → Location → Send my current location. I’ll remember your state. Your pin can be used for photos for 30 minutes. You can also choose a state or skip this step.",
        "🌾 अपने खेत की सरकारी योजनाएँ देखना चाहेंगे? खेत से 📎 → Location चुनकर अपनी जगह भेजें। मैं आपका राज्य याद रखूँगा। फ़ोटो के लिए लोकेशन 30 मिनट तक काम करेगी। आप राज्य खुद भी चुन सकते हैं या आगे बढ़ सकते हैं।",
        "🌾 మీ పొలానికి సంబంధించిన ప్రభుత్వ పథకాలు చూడాలా? పొలం నుంచి 📎 → Location నొక్కి మీ లొకేషన్ పంపండి. మీ రాష్ట్రాన్ని గుర్తుంచుకుంటాను. ఫోటోల కోసం లొకేషన్ 30 నిమిషాలు పనిచేస్తుంది. మీరే రాష్ట్రాన్ని ఎంచుకోవచ్చు లేదా ముందుకు వెళ్లవచ్చు.",
    ),
    "check_scheme": (
        "Tap a scheme to see what it offers, who can apply and what to take with you. You can read everything here.",
        "योजना चुनें। यहीं जानें कि क्या लाभ मिलेगा, कौन आवेदन कर सकता है और क्या कागज़ चाहिए।",
        "పథకం ఎంచుకోండి. ప్రయోజనాలు, అర్హత, కావాల్సిన పత్రాలు, దరఖాస్తు విధానం ఇక్కడే చూడండి.",
    ),
    "benefits": ("Benefits", "लाभ", "ప్రయోజనాలు"),
    "who": ("Eligibility", "पात्रता", "అర్హత"),
    "docs": ("Documents", "ज़रूरी कागज़", "కావాల్సిన పత్రాలు"),
    "apply": ("How to apply", "आवेदन कैसे करें", "దరఖాస్తు విధానం"),
    "official": ("Official details ↗", "सरकारी जानकारी ↗", "అధికారిక వివరాలు ↗"),
    "private_docs": (
        "Confirm the final checklist with the office. Keep documents with you. Do not send ID numbers, bank details or OTPs here.",
        "अंतिम सूची कार्यालय से जाँचें। अपने कागज़ अपने पास रखें। यहाँ पहचान नंबर, बैंक विवरण या ओटीपी न भेजें।",
        "తుది జాబితా కార్యాలయంలో నిర్ధారించుకోండి. పత్రాలు మీ దగ్గరే ఉంచండి. గుర్తింపు నంబర్లు, బ్యాంకు వివరాలు, ఓటీపీ ఇక్కడ పంపకండి.",
    ),
    "verify_rules": (
        "Check current availability and district rules before applying.",
        "आवेदन से पहले जाँचें कि योजना अभी खुली है और जिले में क्या नियम हैं।",
        "దరఖాస్తు చేసే ముందు పథకం ప్రస్తుతం అందుబాటులో ఉందో, జిల్లా నిబంధనలు ఏమిటో తెలుసుకోండి.",
    ),
    "directory": (
        "All schemes on myScheme ↗",
        "myScheme पर सभी योजनाएँ ↗",
        "mySchemeలో అన్ని పథకాలు ↗",
    ),
    "pdf": ("📄 Download PDF", "📄 PDF डाउनलोड करें", "📄 PDF డౌన్‌లోడ్"),
    "track": ("🔎 Track claim", "🔎 दावा देखें", "🔎 క్లెయిమ్ స్థితి"),
    "refresh": ("🔄 Check again", "🔄 फिर देखें", "🔄 మళ్లీ చూడండి"),
    "reported": ("Loss reported", "नुकसान दर्ज हुआ", "పంట నష్టం నమోదైంది"),
    "received": ("All three photos received", "तीनों फ़ोटो मिलीं", "మూడు ఫోటోలు అందాయి"),
    "awaiting": (
        "Waiting for officer review",
        "अधिकारी की जाँच का इंतज़ार है",
        "అధికారి పరిశీలన కోసం వేచి ఉంది",
    ),
    "remaining": ("Send {n} more photo(s)", "अभी {n} फ़ोटो और भेजें", "ఇంకా {n} ఫోటోలు పంపండి"),
    "choose_claim": (
        "Which claim would you like to track? Tap it below.",
        "किस दावे की स्थिति देखनी है? नीचे चुनें।",
        "ఏ క్లెయిమ్ స్థితి తెలుసుకోవాలి? కింద ఎంచుకోండి.",
    ),
    "review_notice": (
        "KisanVaani has received your claim and all three photos for review. Please wait for the review. An officer may call if more details are needed. Save your PDF and tap My Claims for updates.",
        "किसान वाणी में आपका दावा और तीनों फ़ोटो जमा हो गए हैं। कृपया जाँच पूरी होने का इंतज़ार करें। ज़रूरत पड़ने पर अधिकारी आपको फ़ोन कर सकते हैं। अपनी पीडीएफ़ डाउनलोड कर लें। स्थिति जानने के लिए मेरे दावे दबाएँ।",
        "కిసాన్ వాణిలో మీ క్లెయిమ్, మూడు ఫోటోలు నమోదయ్యాయి. దయచేసి అధికారి పరిశీలన పూర్తయ్యే వరకు వేచి ఉండండి. మరిన్ని వివరాలు అవసరమైతే అధికారి మీకు ఫోన్ చేయవచ్చు. మీ పీడీఎఫ్ డౌన్‌లోడ్ చేసుకోండి. స్థితి తెలుసుకోవడానికి నా క్లెయిమ్‌లు నొక్కండి.",
    ),
    "pdf_retry": (
        "PDF delivery failed. Tap Download PDF to try again.",
        "पीडीएफ़ नहीं भेज पाए। फिर से डाउनलोड करें।",
        "పీడీఎఫ్ పంపడం కుదరలేదు. మళ్లీ డౌన్‌లోడ్ నొక్కండి.",
    ),
    "home": (
        "Hi! I’m here to help with your crop claim. 🌱\n\nSend a voice note about what happened, or choose an option below.",
        "नमस्ते! 🌱 फसल के नुकसान का दावा दर्ज करने में मैं आपकी मदद करूँगा।\n\nवॉइस नोट भेजकर बताइए क्या हुआ, या नीचे कोई विकल्प चुनिए।",
        "నమస్కారం! 🌱 పంట నష్టం గురించి వాయిస్ మెసేజ్ పంపండి. క్లెయిమ్ నమోదు చేయడంలో నేను మీకు సహాయం చేస్తాను.\n\nలేదా కింద ఒకటి ఎంచుకోండి.",
    ),
    "report": ("🎙 Report damage", "🎙 नुकसान बताएं", "🎙 నష్టం చెప్పండి"),
    "status": ("📋 My claims", "📋 मेरे दावे", "📋 నా క్లెయిమ్‌లు"),
    "menu": ("Main menu", "मुख्य मेन्यू", "ముఖ్య మెనూ"),
    "start": ("🌐 Language", "🌐 भाषा", "🌐 భాష"),
    "photos": ("📷 Add photos", "📷 फ़ोटो जोड़ें", "📷 ఫోటోలు పంపండి"),
    "file": ("📎 Send as a file", "📎 फ़ाइल कैसे भेजें", "📎 ఫైల్ ఎలా పంపాలి"),
    "pin": ("📍 Share location", "📍 जगह कैसे भेजें", "📍 లొకేషన్ ఎలా పంపాలి"),
    "voice": (
        "Which crop was damaged, and what happened? Type here or hold the microphone to tell me. I’ll ask about anything else I need.",
        "कौन सी फसल खराब हुई और कैसे? यहाँ लिखिए या माइक दबाकर बताइए। बाकी बातें मैं एक-एक करके पूछ लूँगा।",
        "ఏ పంటకు నష్టం జరిగింది? ఎలా జరిగింది? ఇక్కడ రాయండి లేదా మైక్ నొక్కి చెప్పండి. మిగతా వివరాలు ఒక్కొక్కటిగా అడుగుతాను.",
    ),
    "upload": (
        "I couldn’t open that attachment. Try a voice note or send your photo as an original JPEG file.",
        "फ़ाइल नहीं खुली। वॉइस नोट भेजिए या फ़ोटो को असली JPEG फ़ाइल के रूप में भेजिए।",
        "ఆ ఫైల్ తెరవలేకపోయాను. వాయిస్ మెసేజ్ లేదా అసలు JPEG ఫైల్ పంపండి.",
    ),
    "empty": (
        "I don’t see any claims yet. Would you like to tell me what happened?",
        "अभी कोई दावा नहीं मिला। क्या आप फसल के नुकसान के बारे में बताना चाहेंगे?",
        "ఇంకా క్లెయిమ్‌లు లేవు. పంటకు ఏం జరిగిందో చెబుతారా?",
    ),
    "pick": (
        "Which claim are these photos for? Choose one, then send the original file.",
        "ये फ़ोटो किस दावे की हैं? दावा चुनकर असली फ़ाइल भेजिए।",
        "ఈ ఫోటోలు ఏ క్లెయిమ్‌కి? ఒకటి ఎంచుకుని అసలు ఫైల్ పంపండి.",
    ),
    "none": (
        "None of your claims need photos right now.",
        "अभी किसी दावे के लिए फ़ोटो की ज़रूरत नहीं है।",
        "ప్రస్తుతం మీ క్లెయిమ్‌లకు ఫోటోలు అవసరం లేదు.",
    ),
    "compressed": (
        "This photo has no location. Share your field location once, then resend the photo from Gallery. You can also send the original JPEG with GPS as a file.",
        "फ़ोटो में जगह नहीं मिली। खेत से एक बार लोकेशन भेजकर गैलरी से फ़ोटो फिर भेजिए। या GPS वाली असली JPEG फ़ाइल भेजिए।",
        "ఫోటోలో లొకేషన్ లేదు. పొలం నుంచి ఒకసారి లొకేషన్ పంపి, గ్యాలరీ నుంచి మళ్లీ ఫోటో పంపండి. లేదా GPS ఉన్న అసలు JPEG ఫైల్ పంపండి.",
    ),
    "ready": (
        "Your location is saved. Send the next photo straight from Gallery or attach a JPEG file.",
        "लोकेशन सेव है। अगली फ़ोटो सीधे गैलरी से या JPEG फ़ाइल के रूप में भेजिए।",
        "మీ లొకేషన్ ఉంది. తర్వాతి ఫోటోను గ్యాలరీ నుంచి లేదా JPEG ఫైల్‌గా పంపండి.",
    ),
    "guide": (
        "Tap 📎 → File and choose the original JPEG. Send three different views of the damage, one at a time. If the photos have no GPS, share your location from the field first.",
        "📎 → File से असली JPEG चुनिए। नुकसान की तीन अलग-अलग फ़ोटो एक-एक करके भेजिए। GPS न हो तो पहले खेत से लोकेशन भेजिए।",
        "📎 → File నొక్కి అసలు JPEG ఎంచుకోండి. నష్టాన్ని మూడు కోణాల్లో తీసి ఒక్కొక్కటిగా పంపండి. GPS లేకుంటే ముందుగా పొలం నుంచి లొకేషన్ పంపండి.",
    ),
    "location": (
        "At the field, tap 📎 → Location → Send my current location. Then send your photos from Gallery within 30 minutes.",
        "खेत में 📎 → Location से अपनी मौजूदा जगह भेजिए। फिर 30 मिनट में गैलरी से फ़ोटो भेजिए।",
        "పొలంలో 📎 → Location ద్వారా మీ ప్రస్తుత లొకేషన్ పంపండి. తర్వాత 30 నిమిషాల్లో గ్యాలరీ నుంచి ఫోటోలు పంపండి.",
    ),
    "saved": (
        "Location saved for 30 minutes ✅ Send your photos from Gallery, one at a time. If you sent a photo before sharing your location, please resend it now.",
        "लोकेशन 30 मिनट के लिए सेव हो गई ✅ गैलरी से एक-एक करके फ़ोटो भेजिए। लोकेशन से पहले भेजी हुई फ़ोटो अब दोबारा भेजिए।",
        "మీ లొకేషన్ 30 నిమిషాల పాటు సేవ్ అయింది ✅ గ్యాలరీ నుంచి ఒక్కో ఫోటో పంపండి. లొకేషన్ కంటే ముందు పంపిన ఫోటోను ఇప్పుడు మళ్లీ పంపండి.",
    ),
    "missing": (
        "I couldn’t check this photo’s location or time. Try the original JPEG or share your location from the field and resend the file.",
        "फ़ोटो की जगह या समय नहीं मिला। असली JPEG भेजिए या खेत की लोकेशन भेजकर फ़ाइल फिर भेजिए।",
        "ఫోటో స్థలం లేదా సమయం తెలియలేదు. అసలు JPEG పంపండి లేదా పొలం లొకేషన్ పంపి ఫైల్ మళ్లీ పంపండి.",
    ),
    "done": (
        "Thanks, I’ve recorded your claim. Next, send three photos of the damage.",
        "धन्यवाद, आपका दावा दर्ज हो गया। अब नुकसान की तीन फ़ोटो भेजिए।",
        "మీ క్లెయిమ్ నమోదైంది. ఇప్పుడు పంట నష్టం కనిపించే మూడు ఫోటోలు పంపండి.",
    ),
    "next": (
        "Got it! Please send another view of the damage.",
        "फ़ोटो मिल गई! अब दूसरे कोण से ली हुई फ़ोटो भेजिए।",
        "ఫోటో వచ్చింది! మరో కోణం నుంచి తీసిన ఫోటో పంపండి.",
    ),
    "last": ("Just one more photo to go.", "बस एक और फ़ोटो भेजिए।", "ఇంకో ఫోటో పంపితే చాలు."),
    "pass": (
        "All three photos passed the checks. You can track your claim below.",
        "तीनों फ़ोटो की जाँच हो गई। नीचे दावे की स्थिति देखिए।",
        "మూడు ఫోటోల తనిఖీ పూర్తయింది. కింద క్లెయిమ్ స్థితి చూడండి.",
    ),
    "submitted": ("Submitted", "दर्ज हुआ", "నమోదైంది"),
    "under_review": ("Under review", "जाँच जारी है", "పరిశీలనలో ఉంది"),
    "returned": (
        "Returned for more information",
        "अधिक जानकारी के लिए लौटाया गया",
        "మరింత సమాచారం కోసం తిరిగి పంపబడింది",
    ),
    "verified": ("Verified", "जाँच पूरी हुई", "ధృవీకరించారు"),
    "approved": ("Approved", "मंज़ूर हुआ", "ఆమోదించారు"),
    "rejected": ("Rejected", "अस्वीकृत", "తిరస్కరించారు"),
    "withdrawn": (
        "Withdrawn by farmer",
        "किसान ने दावा वापस लिया",
        "రైతు క్లెయిమ్‌ను ఉపసంహరించుకున్నారు",
    ),
    "contact_retry": (
        "Please share your own contact, or type /profile followed by your name and mobile number.",
        "अपना संपर्क साझा करें या /profile के बाद अपना नाम और मोबाइल नंबर लिखें।",
        "మీ సొంత కాంటాక్ట్ పంపండి లేదా /profile తర్వాత మీ పేరు, మొబైల్ నంబర్ రాయండి.",
    ),
    "settled": ("Settled", "निपटारा हुआ", "పరిష్కరించారు"),
}


def say(key: str, lang: Language) -> str:
    return COPY[key][("en", "hi", "te").index(lang)]


def choices(lang: Language, *keys: str) -> Keyboard:
    return [[(say(key, lang), "act:" + key) for key in keys]]


def action(data: str | None) -> str | None:
    if not data:
        return None
    if re.fullmatch(r"crop:[a-f0-9]{12}:[0-4]|list:(?:live|saved):[0-9]{1,3}", data):
        return data
    if data.startswith("pick:") and GUIDE_ACTION.fullmatch(
        "guide:" + data[5:] + ":benefits"
    ):
        return data
    if data in ("lang:en", "lang:te", "lang:hi"):
        return "language " + data[5:]
    if re.fullmatch(
        r"act:(profile|report|menu|start|status|file|pin|photos|schemes|states|guides|alerts|subscribe|unsubscribe|latest)",
        data,
    ):
        return data[4:]
    if GUIDE_ACTION.fullmatch(data):
        return data
    if re.fullmatch(r"village:[a-f0-9]{12}:(?:[0-2]|other)", data):
        return data
    if re.fullmatch(r"states?:[0-9]{1,2}", data):
        return data
    if re.fullmatch(r"claims:[0-9]{1,6}", data):
        return data
    if re.fullmatch(r"(photos|pdf|track):KV-[0-9]{4}-[0-9]{6}", data):
        return data.replace(":", " ")
    return None
