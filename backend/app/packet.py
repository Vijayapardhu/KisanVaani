from datetime import UTC
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from .db import Claim
from .groq import IST

for name in ("Telugu", "Devanagari"):
    pdfmetrics.registerFont(
        TTFont(
            name, str(Path(__file__).parent / "fonts" / (name + ".ttf")), shapable=True
        )
    )


def packet(claim: Claim, farmer: str, path: Path) -> None:
    pdf = Canvas(str(path), pagesize=A4)
    pdf.setTitle(claim.id)
    pdf.setFillColorRGB(0.04, 0.27, 0.21)
    pdf.rect(0, 685, 596, 160, fill=1, stroke=0)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.setFont("Helvetica-Bold", 21)
    pdf.drawString(42, 790, "KisanVaani   /   Crop loss intimation")
    pdf.setFont("Telugu", 14)
    pdf.drawString(42, 754, "పంట నష్టం", shaping=True)
    pdf.setFont("Devanagari", 14)
    pdf.drawString(180, 754, "फसल हानि", shaping=True)
    pdf.setFont("Helvetica", 14)
    pdf.drawString(42, 713, claim.id)
    month = claim.loss_date.month
    season = "Kharif" if 6 <= month <= 10 else "Zaid" if 3 <= month <= 5 else "Rabi"
    notified = claim.created_at.replace(tzinfo=UTC).astimezone(IST)
    rows = [
        ("Farmer (demo name)", farmer),
        ("Crop", claim.crop),
        ("Season (estimated)", season),
        ("Insured area (reported)", f"{claim.area_acres:g} acres"),
        ("Cause of loss", claim.damage_type),
        ("Date of loss", str(claim.loss_date)),
        ("Date of intimation", notified.strftime("%d %b %Y, %H:%M IST")),
        ("Village", claim.village),
        ("Survey number", claim.survey_no),
        ("Evidence", "0 photos received  /  3 originals required"),
    ]
    for index, (title, value) in enumerate(rows):
        y = 641 - index * 53
        pdf.setFillColorRGB(0.14, 0.27, 0.23)
        pdf.setFont("Helvetica", 11)
        pdf.drawString(42, y, title)
        font = (
            "Telugu"
            if any("\u0c00" <= c <= "\u0c7f" for c in value)
            else (
                "Devanagari"
                if any("\u0900" <= c <= "\u097f" for c in value)
                else "Helvetica-Bold"
            )
        )
        pdf.setFont(font, min(13, 330 / pdfmetrics.stringWidth(value, font, 1)))
        pdf.drawString(204, y, value, shaping=font != "Helvetica-Bold")
        pdf.setStrokeColorRGB(0.8, 0.86, 0.83)
        pdf.line(42, y - 18, 551, y - 18)
    pdf.setFont("Helvetica", 10)
    pdf.drawString(
        42, 70, "Sandbox draft only. No claim has been filed with an insurer."
    )
    pdf.save()
