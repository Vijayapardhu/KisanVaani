"""Register the Telegram webhook using values from the repository .env."""

import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from pydantic import ValidationError


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    os.environ.setdefault("DATABASE_PATH", str(root / "local.db"))
    from app.channel import Channel, telegram_ready

    try:
        cfg = Channel()
    except ValidationError as error:
        raise SystemExit("Invalid .env configuration: " + str(error)) from None
    if (
        not telegram_ready(cfg)
        or not cfg.telegram_bot_username
        or not cfg.telegram_webhook_secret
    ):
        raise SystemExit(
            "Set TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_USERNAME and "
            "TELEGRAM_WEBHOOK_SECRET in .env first."
        )
    token = cfg.telegram_bot_token.get_secret_value()
    api = f"https://api.telegram.org/bot{token}"
    hooked = httpx.post(
        api + "/setWebhook",
        json={
            "url": cfg.public_base_url + "/webhook/telegram",
            "secret_token": cfg.telegram_webhook_secret.get_secret_value(),
            "allowed_updates": ["message", "callback_query"],
        },
        timeout=20,
    )
    payload = hooked.json()
    if hooked.status_code != 200 or not payload.get("ok"):
        raise SystemExit("Telegram setWebhook failed")
    print("Webhook set:", cfg.public_base_url + "/webhook/telegram")
    info = httpx.post(api + "/getWebhookInfo", timeout=20).json()
    if info.get("ok"):
        data = info.get("result", {})
        print("URL:", data.get("url"))
        print("Allowed updates:", data.get("allowed_updates"))
        print("Pending updates:", data.get("pending_update_count", 0))
        if data.get("last_error_message"):
            print("Last error:", data["last_error_message"])
    me = httpx.post(api + "/getMe", timeout=20).json()
    if me.get("ok"):
        print("Bot:", "@" + str(me.get("result", {}).get("username")))


if __name__ == "__main__":
    main()
