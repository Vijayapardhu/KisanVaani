import secrets
from datetime import UTC
from io import BytesIO
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from .config import settings
from .db import Claim
from .groq import IST

for name in ("Telugu", "Devanagari"):
    pdfmetrics.registerFont(
        TTFont(
            name, str(Path(__file__).parent / "fonts" / (name + ".ttf")), shapable=True
        )
    )


media = settings.database_path.parent / "media"


def allocate(extension: str) -> Path:
    media.mkdir(exist_ok=True)
    return media / (secrets.token_hex(32) + extension)


def packet(
    claim: Claim,
    farmer: str | None,
    path: Path | BytesIO,
    phone: str | None = None,
    *,
    photos_received: bool = False,
) -> None:
    from reportlab.lib.colors import HexColor

    pdf = Canvas(str(path) if isinstance(path, Path) else path, pagesize=A4)
    pdf.setTitle(f"KisanVaani • {claim.id}")
    pdf.setAuthor("KisanVaani")
    green, ink, gray, gold = "#113E34", "#193B34", "#4C635C", "#9D712F"
    width = A4[0]
    left, right = 48, width - 48

    def line(y, color="#CDD8D1", weight=0.6):
        pdf.setStrokeColor(HexColor(color))
        pdf.setLineWidth(weight)
        pdf.line(left, y, right, y)

    def text(x, y, value, size=11, font="Helvetica", color=ink, limit=330, align=False):
        value = " ".join(str(value or "").split()) or "Not supplied"
        if any("\u0c00" <= c <= "\u0c7f" for c in value):
            font = "Telugu"
        elif any("\u0900" <= c <= "\u097f" for c in value):
            font = "Devanagari"
        pdf.setFillColor(HexColor(color))
        pdf.setFont(
            font,
            min(size, size * limit / max(1, pdfmetrics.stringWidth(value, font, size))),
        )
        if align:
            pdf.drawRightString(x, y, value)
        else:
            pdf.drawString(x, y, value, shaping=font in ("Telugu", "Devanagari"))

    pdf.setStrokeColor(HexColor("#C5B38D"))
    pdf.setLineWidth(0.7)
    pdf.rect(24, 24, width - 48, A4[1] - 48)
    text(left, 777, "KisanVaani", 25, "Times-Bold", green)
    text(
        right,
        785,
        "SAMPLE RECEIPT" if claim.id.startswith("SAMPLE") else "SANDBOX RECEIPT",
        9,
        "Helvetica-Bold",
        gold,
        align=True,
    )
    text(right, 765, claim.id, 14, "Helvetica-Bold", green, align=True)
    line(749, green, 1.7)
    line(745, gold)
    text(left, 699, "Crop loss report receipt", 30, "Times-Bold", green, 460)
    text(left, 670, "పంట నష్టం నివేదిక రసీదు", 13, color=gray)
    text(256, 670, "फसल नुकसान रिपोर्ट की रसीद", 13, color=gray)
    notified = claim.created_at.replace(tzinfo=UTC).astimezone(IST)
    month = claim.loss_date.month
    season = "Kharif" if 6 <= month <= 10 else "Zaid" if 3 <= month <= 5 else "Rabi"
    status = str(claim.status).replace("_", " ").capitalize()
    if status == "Submitted":
        status = "Awaiting officer review" if photos_received else "Awaiting photos"
    pdf.setFillColor(HexColor("#EAF2EB"))
    pdf.rect(left, 589, right - left, 58, fill=1, stroke=0)
    for x, label, value in [
        (left + 14, "REPORT DATE", notified.strftime("%d %b %Y, %H:%M IST")),
        (307, "CURRENT STATUS", status),
    ]:
        text(x, 625, label, 8.5, "Helvetica-Bold", gray)
        text(x, 604, value, 12, "Helvetica-Bold", green)
    text(left, 555, "Farmer and land details", 17, "Times-Bold", green)
    line(544, gold)

    def row(y, label, value):
        text(left, y, label, 11, color=gray, limit=151)
        text(221, y, value, 12, "Helvetica-Bold", ink, 320)
        line(y - 12)

    row(521, "Farmer name", farmer)
    row(491, "Mobile number", phone or "Not shared")
    row(461, "Village", claim.village)
    row(431, "Survey number", claim.survey_no)
    text(left, 391, "Reported damage", 17, "Times-Bold", green)
    line(381, gold)
    row(362, "Crop", claim.crop)
    row(326, "Cause of loss", str(claim.damage_type).replace("/", " / ").capitalize())
    row(
        290,
        "Affected area",
        f"{claim.area_acres:g} " + ("acre" if claim.area_acres == 1 else "acres"),
    )
    row(254, "Date of loss", claim.loss_date.strftime("%d %b %Y"))
    row(218, "Season (estimated)", season)
    row(
        182,
        "Photographic evidence",
        "3/3 photos received"
        if photos_received
        else (
            "Claim withdrawn" if status == "Withdrawn" else "Photo submission pending"
        ),
    )
    text(left, 134, "Keep this receipt for your records.", 14, "Times-Bold", green)
    text(
        left,
        114,
        "Open My Claims in KisanVaani and select the report number to check its latest status.",
        10,
        "Helvetica",
        gray,
        490,
    )
    line(91, green, 1)
    text(
        left,
        66,
        "Sandbox draft only. No claim has been filed with an insurer.",
        10,
        "Helvetica-Bold",
        green,
        430,
    )
    text(right, 66, "1 / 1", 10, "Helvetica", gray, align=True)
    pdf.showPage()
    pdf.save()
