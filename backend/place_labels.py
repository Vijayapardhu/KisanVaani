"""Build-time script labels for the GeoNames India index. Requires indic-transliteration."""

import re
from functools import lru_cache
from unicodedata import normalize

from indic_transliteration import sanscript as sc

# GeoNames sometimes lists historical names before the present local spelling.
PREFERRED = {
    "Vijayawada": ("విజయవాడ", "विजयवाड़ा"),
    "Tirupati": ("తిరుపతి", "तिरुपति"),
    "Avilala": ("అవిలాల", "अविलाल"),
    "Akkarampalle": ("అక్కరంపల్లె", "अक्करंपल्ले"),
    "Visakhapatnam": ("విశాఖపట్నం", "विशाखापत्तनम"),
    "Guntur": ("గుంటూరు", "गुंटूर"),
    "Hyderabad": ("హైదరాబాద్", "हैदराबाद"),
    "Kachiguda": ("కాచిగూడ", "काचीगुड़ा"),
    "Goshamahal": ("గోషామహల్", "गोशामहल"),
    "Malakpet": ("మలక్‌పేట్", "मलकपेट"),
    "Mumbai": ("ముంబై", "मुंबई"),
    "Delhi": ("ఢిల్లీ", "दिल्ली"),
    "Patna": ("పాట్నా", "पटना"),
    "Bengaluru": ("బెంగళూరు", "बेंगलुरु"),
    "Chennai": ("చెన్నై", "चेन्नई"),
}


@lru_cache(maxsize=50000)
def phonetic(name):
    # GeoNames uses English digraphs alongside romanized Indian vowels.
    text = normalize("NFC", name.lower())
    text = re.sub("[^a-zāīūōēṭḍṇṅñśṣḷṁṃ0-9 -]", "", text)
    for a, b in (
        ("chh", "C"),
        ("ch", "c"),
        ("C", "ch"),
        ("sh", "ś"),
        ("aa", "ā"),
        ("ee", "ī"),
        ("oo", "ū"),
        ("w", "v"),
        ("x", "ks"),
        ("q", "k"),
        ("z", "j"),
        ("f", "ph"),
        ("ṃ", "ṁ"),
    ):
        text = text.replace(a, b)
    text = re.sub(r"(?<=[aāiīuūeoēō])(?:n(?=[kgcjṭḍtd])|m(?=[pb]|\b))", "ṁ", text)
    text = text.replace("o", "ō").replace("e", "ē").replace("pallē", "palle")
    te = sc.transliterate(text, sc.ISO, sc.TELUGU)
    hi = sc.transliterate(text, sc.ISO, sc.DEVANAGARI).replace("ॆ", "े").replace("ॊ", "ो")
    return te, re.sub(r"्(?=$|[ -])", "", hi)


def labels(name, original, aliases):
    if name in PREFERRED:
        return PREFERRED[name]
    out = []
    for target, script in zip(phonetic(original), ("ఀ-౿", "ऀ-ॿ"), strict=True):

        def valid(x, script=script):
            return re.fullmatch(
                f"[{script} 0-9().\\-\\u200c\\u200d]+", x
            ) and re.search(f"[{script}]", x)

        native = next((a for a in aliases if valid(a)), None)
        clean = re.sub(f"[^{script} 0-9().\\-]", "", target).strip()
        out.append(native or (clean if valid(clean) else ""))
    return tuple(out)
