from pathlib import Path

import questionary
from telethon import TelegramClient

from .client import build_session, save_summary_bundle, summarize_chat
from .config import settings
from .dialogs import get_dialogs
from .summarizer import SummarizerOptions

OUTPUT_DIR = Path("summaries")
TIMEFRAME_OPTIONS = [
    ("Last 6 hours", "6H"),
    ("Last 24 hours", "1D"),
    ("Last 3 days", "3D"),
    ("Last week", "1W"),
    ("Last 2 weeks", "2W"),
    ("Last month", "1M"),
]


async def run_cli_summarize(
    output_dir: Path | None = None,
    custom_prompt: str | None = None,
    summarizer: SummarizerOptions | None = None,
) -> None:
    client = TelegramClient(
        build_session(),
        settings.telegram_api_id,
        settings.telegram_api_hash,
    )
    await client.start()

    try:
        dialogs = await get_dialogs(client)
        if not dialogs:
            print("No chats found.")
            return

        by_label = {dialog.label: dialog for dialog in dialogs}
        selected_label = await questionary.autocomplete(
            "Select a chat (type to filter):",
            choices=list(by_label),
            match_middle=True,
            validate=lambda value: value in by_label or "Please select from the list",
        ).ask_async()
        if selected_label is None:
            print("Cancelled.")
            return

        timeframe_text = await questionary.select(
            "Select timeframe:",
            choices=[
                questionary.Choice(title=label, value=value)
                for label, value in TIMEFRAME_OPTIONS
            ],
            use_arrow_keys=True,
        ).ask_async()
        if timeframe_text is None:
            print("Cancelled.")
            return

        selected = by_label[selected_label]
        bundle = await summarize_chat(
            client,
            selected.entity,
            timeframe_text,
            custom_prompt,
            summarizer,
        )
        summary_path, messages_path = save_summary_bundle(
            output_dir or OUTPUT_DIR,
            selected,
            timeframe_text,
            bundle,
        )
        print(f"Summary saved to: {summary_path}")
        print(f"Messages saved to: {messages_path}")
    finally:
        await client.disconnect()
