import asyncio
import os

from telethon import TelegramClient
from telethon.sessions import StringSession


async def main() -> None:
    api_id = os.environ.get("TELEGRAM_API_ID")
    api_hash = os.environ.get("TELEGRAM_API_HASH")

    if not api_id:
        api_id = input("Enter your TELEGRAM_API_ID: ").strip()
    if not api_hash:
        api_hash = input("Enter your TELEGRAM_API_HASH: ").strip()

    print("Connecting to Telegram. Complete the phone and code prompts.\n")

    async with TelegramClient(StringSession(), int(api_id), api_hash) as client:
        session_string = client.session.save()
        print("Add this to your .env:\n")
        print(f"TELEGRAM_STRING_SESSION={session_string}\n")
        print("Keep this value private.")


if __name__ == "__main__":
    asyncio.run(main())
