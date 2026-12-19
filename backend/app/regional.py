"""Reviewed field patterns for individual agriculture department formats."""

import re


def regional(state: str, text: str) -> dict:
    def has(*parts):
        return all(p in text for p in parts)

    if state == "Arunachal Pradesh" and has(
        "Aadhaar Card PAN Card Passbook front page",
        "No due certificate from bank",
        "Land availability Certificate",
        "DPR ST",
    ):
        return {
            "docs": [
                "Prepare identity and tax cards (Aadhaar and PAN), the first passbook page, bank clearance, land availability certificate, detailed project report and applicable ST proof.",
                "आधार, पैन, पासबुक का पहला पन्ना, बैंक का अदेय प्रमाण, भूमि उपलब्धता प्रमाण, परियोजना रिपोर्ट और लागू एसटी प्रमाण तैयार रखें।",
                "ఆధార్, పాన్, పాస్‌బుక్ తొలి పేజీ, బ్యాంకు బకాయిలు లేవని ధ్రువపత్రం, భూమి అందుబాటు పత్రం, ప్రాజెక్టు నివేదిక, వర్తించే ఎస్టీ రుజువు సిద్ధం చేసుకోండి.",
            ]
        }
    if state == "Bihar" and has("OFMAS", "ऑनलाइन आवेदन", "आवेदन की प्रगति"):
        return {
            "apply": [
                "Submit the machinery subsidy request on Bihar OFMAS. Use the application status option there to track it.",
                "बिहार के ओएफएमएएस पोर्टल पर यंत्र के लिए अनुदान आवेदन दें। उसी पोर्टल पर आवेदन की स्थिति देखें।",
                "బిహార్ ఓఎఫ్‌ఎంఏఎస్ పోర్టల్‌లో యంత్రం రాయితీ కోసం దరఖాస్తు చేసి అదే పోర్టల్‌లో స్థితి చూడండి.",
            ]
        }
    if state == "Chhattisgarh" and has(
        "subsidy for paddy sold", "Integrated Farmer Portal"
    ):
        return {
            "benefits": [
                "The subsidy is linked to the farmer’s paddy sales.",
                "किसान को बेचे हुए धान के आधार पर अनुदान मिलता है।",
                "రైతు అమ్మిన ధాన్యం ఆధారంగా రాయితీ లభిస్తుంది.",
            ],
            "apply": [
                "Register through the state’s Integrated Farmer Portal.",
                "राज्य के एकीकृत किसान पोर्टल पर पंजीकरण करें।",
                "రాష్ట్ర సమీకృత రైతు పోర్టల్‌లో నమోదు చేసుకోండి.",
            ],
        }
    if state == "Jammu and Kashmir":
        m = re.search(r"Anti-hail net subsidy (\d+)-(\d+)%", text)
        if m and 0 < int(m[1]) <= int(m[2]) <= 100:
            rate = f"{m[1]}–{m[2]}%"
            return {
                "benefits": [
                    f"The district lists {rate} assistance for orchard hail nets. Confirm the cap and current availability.",
                    f"जिले में बागों की ओला रोधी जाली के लिए {rate} सहायता बताई गई है। सीमा और उपलब्धता जाँचें।",
                    f"తోటల్లో వడగళ్ల రక్షణ వలలకు జిల్లా ప్రకారం {rate} సాయం ఉంది. గరిష్ఠ పరిమితి, లభ్యత చూసుకోండి.",
                ]
            }
    if state == "Lakshadweep" and has("Copra drier", "subsidized", "Coconut climbers"):
        return {
            "benefits": [
                "The coconut programme lists help with copra dryer costs and insurance for coconut climbers.",
                "नारियल योजना में कोपरा सुखाने के उपकरण की लागत में सहायता और पेड़ चढ़ने वाले श्रमिकों का बीमा शामिल है।",
                "కొబ్బరి ఎండబెట్టే యంత్రాలకు రాయితీ, కొబ్బరి చెట్లు ఎక్కే కార్మికులకు బీమా అందుబాటులో ఉన్నాయి.",
            ]
        }
    if state == "Madhya Pradesh":
        m = re.search(r"वर्ष में कुल राशि रू\s*([0-9,]+)/- तीन समान", text)
        if m and has("पटवारी", "पीएमकिसान", "आवेदन शुल्क लागू नहीं"):
            a = f"{int(m[1].replace(',', '')):,}"
            return {
                "benefits": [
                    f"The state lists ₹{a} annually in three equal payments.",
                    f"राज्य सरकार के अनुसार सालाना ₹{a} तीन बराबर किस्तों में मिलते हैं।",
                    f"రాష్ట్రం ప్రకారం ఏటా ₹{a} మూడు సమాన విడతల్లో అందుతాయి.",
                ],
                "apply": [
                    "Eligible PM-KISAN beneficiaries can apply through their patwari without an application fee.",
                    "पात्र पीएम-किसान लाभार्थी अपने पटवारी के माध्यम से बिना शुल्क आवेदन कर सकते हैं।",
                    "అర్హులైన పీఎం కిసాన్ లబ్ధిదారులు పట్వారీ ద్వారా రుసుము లేకుండా దరఖాస్తు చేయవచ్చు.",
                ],
            }
    if state == "Meghalaya":
        m = re.search(
            r"initial mobilization fund of Rs\.\s*([0-9,]+)/- to each member", text
        )
        if m:
            a = f"{int(m[1].replace(',', '')):,}"
            return {
                "benefits": [
                    f"FOCUS lists ₹{a} in initial support per producer group member.",
                    f"फोकस में उत्पादक समूह के हर सदस्य के लिए शुरुआती मदद ₹{a} है।",
                    f"ఫోకస్‌లో ఉత్పత్తిదారుల బృంద సభ్యుడికి ప్రారంభ సాయం ₹{a}.",
                ]
            }
    if state == "Mizoram" and has("interest-free loans", "government bank guarantees"):
        return {
            "benefits": [
                "The launch notice describes interest support on loans and government guarantees. Check which projects qualify.",
                "घोषणा में ऋण के ब्याज में सहायता और सरकारी गारंटी का उल्लेख है। अपने प्रोजेक्ट की पात्रता जाँचें।",
                "ప్రకటనలో రుణ వడ్డీకి సహాయం, ప్రభుత్వ హామీల ప్రస్తావన ఉంది. మీ ప్రాజెక్టు అర్హత చూసుకోండి.",
            ]
        }
    if state == "Uttar Pradesh" and has(
        "Fatehpur", "direct benefit transfer", "Bee keeping"
    ):
        return {
            "benefits": [
                "In Fatehpur, this project lists beekeeping and orchard support with payments to the farmer’s bank account. Confirm coverage elsewhere.",
                "फतेहपुर में बागवानी और मधुमक्खी पालन की सहायता सीधे खाते में दी जाती है। अन्य जिलों की स्थिति जाँचें।",
                "ఫతేపూర్‌లో తోటలు, తేనెటీగల పెంపకానికి సాయం రైతు ఖాతాలో జమ అవుతుంది. ఇతర జిల్లాల్లో లభ్యత అడగండి.",
            ]
        }
    return {}
