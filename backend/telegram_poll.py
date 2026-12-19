"""Forward Telegram long polls to the local, authenticated Telegram worker."""

import os
import socket
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

LOCAL = "http://127.0.0.1:8011/webhook/telegram"
UPDATES = ["message", "callback_query"]


def forward(client, secret, update):
    response = client.post(
        LOCAL,
        headers={"X-Telegram-Bot-Api-Secret-Token": secret},
        json=update,
        timeout=15,
    )
    response.raise_for_status()
    if response.json().get("ok") is not True:
        raise ValueError("Local worker did not accept update")


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    secret = os.environ["TELEGRAM_WEBHOOK_SECRET"]
    base = "https://api.telegram.org/bot" + os.environ["TELEGRAM_BOT_TOKEN"]
    previous = os.environ["PUBLIC_BASE_URL"].rstrip("/") + "/webhook/telegram"
    with socket.socket() as lock, httpx.Client(trust_env=False) as client:
        # Only one local poller may own this bot's queue.
        lock.bind(("127.0.0.1", 8012))

        def telegram(method, **payload):
            response = client.post(base + "/" + method, json=payload, timeout=40)
            response.raise_for_status()
            return response.json()["result"]

        forward(client, secret, {"update_id": 0})
        info = telegram("getWebhookInfo")
        if info["url"] not in ("", previous):
            raise SystemExit("Unexpected webhook address. No changes made.")
        if info["url"]:
            telegram("deleteWebhook", drop_pending_updates=False)
        try:
            batch = telegram("getUpdates", timeout=0, allowed_updates=UPDATES)
        except (httpx.HTTPError, KeyError, ValueError):
            if info["url"]:
                telegram(
                    "setWebhook",
                    url=previous,
                    secret_token=secret,
                    allowed_updates=UPDATES,
                    drop_pending_updates=False,
                )
            raise
        print("Polling connected. Local worker ready.", flush=True)
        offset = None
        delay = 2
        started = time.monotonic()
        while True:
            try:
                for update in batch:
                    if offset is not None and update["update_id"] < offset:
                        continue
                    forward(client, secret, update)
                    offset = update["update_id"] + 1
                    print("Update accepted by local worker.", flush=True)
                params = {} if offset is None else {"offset": offset}
                batch = telegram(
                    "getUpdates", timeout=20, allowed_updates=UPDATES, **params
                )
                delay = 2
                if started is not None:
                    print("First long poll completed.", flush=True)
                    started = None
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status == 409:
                    raise SystemExit(
                        "Another receiver is active. Polling stopped."
                    ) from None
                print(
                    "Retrying poll or local delivery",
                    type(exc).__name__,
                    status,
                    flush=True,
                )
                time.sleep(delay)
                delay = min(30, delay * 2)


if __name__ == "__main__":
    try:
        main()
    except (httpx.HTTPError, KeyError, ValueError, OSError) as error:
        # Telegram request URLs contain the private bot token.
        raise SystemExit("Polling startup failed: " + type(error).__name__) from None
