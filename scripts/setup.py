from pathlib import Path
from secrets import token_urlsafe

root = Path(__file__).resolve().parents[1]
template = (root / ".env.example").read_text()
for key in (
    "JWT_SECRET",
    "FARMER_PASSWORD",
    "OFFICER_PASSWORD",
    "ADMIN_PASSWORD",
    "VAA_PASSWORD",
    "MAO_PASSWORD",
):
    template = template.replace(f"{key}=\n", f"{key}={token_urlsafe(32)}\n")
with (root / ".env").open("x") as file:
    file.write(template)
print("Created .env with unique credentials.")
