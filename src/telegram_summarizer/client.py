import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import questionary
from telethon import TelegramClient, events
from telethon.errors import RPCError
from telethon.hints import EntityLike
from telethon.sessions import StringSession
from telethon.tl.types import Channel, Chat, User

from .config import settings
from .dialogs import ChatInfo, DialogOption, describe_chat, get_dialogs
from .formatter import format_messages
from .logging import get_logger
from .message_fetcher import fetch_messages_in_timeframe
from .summarizer import SummarizerOptions, generate_summary
from .timeframe import TimeframeResult, parse_timeframe

log = get_logger(__name__)

DRY_RUN_DIR = Path("dry_runs")
ALL_CHATS_LABEL = "\U0001f30d All chats"
SUMMARIZE_PATTERN = re.compile(r"^/summarize(?:\s+(.+))?$", re.IGNORECASE)
TIMEFRAME_TOKEN = re.compile(r"^\d+[HDWM]$", re.IGNORECASE)


@dataclass(slots=True)
class RunState:
    dry_run: bool
    summarizer: SummarizerOptions
    allowed_chat_ids: set[int] | None = None


@dataclass(frozen=True, slots=True)
class SummaryBundle:
    timeframe: TimeframeResult
    message_count: int
    formatted_messages: str
    summary: str


class NoMessagesError(Exception):
    pass


def build_session() -> StringSession | str:
    if settings.telegram_string_session:
        return StringSession(settings.telegram_string_session)
    return str(settings.get_session_path())


def create_client(state: RunState) -> TelegramClient:
    client = TelegramClient(
        build_session(),
        settings.telegram_api_id,
        settings.telegram_api_hash,
    )
    register_handlers(client, state)
    return client


def parse_summarize_args(raw_args: str) -> tuple[str, str | None]:
    text = raw_args.strip()
    if not text:
        return "1D", None

    first, *rest = text.split(None, 1)
    if TIMEFRAME_TOKEN.fullmatch(first):
        return first.upper(), rest[0] if rest else None
    return "1D", text


def split_message(text: str, max_length: int = 4096) -> list[str]:
    if len(text) <= max_length:
        return [text]

    chunks: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= max_length:
            chunks.append(remaining)
            break

        split_at = remaining.rfind("\n", 0, max_length)
        if split_at < max_length // 2:
            split_at = remaining.rfind(" ", 0, max_length)
        if split_at < max_length // 2:
            split_at = max_length

        chunks.append(remaining[:split_at])
        remaining = remaining[split_at:].lstrip()

    return chunks


def sanitize_filename(value: str) -> str:
    return re.sub(r"[^\w\-]+", "_", value).strip("_") or "chat"


def build_output_document(
    chat: ChatInfo,
    timeframe: TimeframeResult,
    message_count: int,
    summary: str,
) -> str:
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return (
        f"# Chat Summary: {chat.name}\n\n"
        f"**Generated:** {generated_at}\n"
        f"**Timeframe:** {timeframe.description}\n"
        f"**Messages:** {message_count}\n"
        f"**Chat Type:** {chat.kind}\n\n"
        f"---\n\n"
        f"{summary}\n"
    )


async def summarize_chat(
    client: TelegramClient,
    chat: EntityLike,
    timeframe_text: str,
    custom_prompt: str | None = None,
    summarizer: SummarizerOptions | None = None,
) -> SummaryBundle:
    timeframe = parse_timeframe(timeframe_text)
    messages = await fetch_messages_in_timeframe(client, chat, timeframe.start_date)
    if not messages:
        raise NoMessagesError(timeframe.description)

    return SummaryBundle(
        timeframe=timeframe,
        message_count=len(messages),
        formatted_messages=format_messages(messages),
        summary=await generate_summary(messages, timeframe, custom_prompt, summarizer),
    )


def save_summary_bundle(
    output_dir: Path,
    chat: ChatInfo | DialogOption,
    timeframe_text: str,
    bundle: SummaryBundle,
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = f"{timestamp}_{sanitize_filename(chat.name)}_{timeframe_text}"

    summary_path = output_dir / f"{base_name}.md"
    messages_path = output_dir / f"{base_name}_messages.txt"

    summary_path.write_text(
        build_output_document(chat, bundle.timeframe, bundle.message_count, bundle.summary),
        encoding="utf-8",
    )
    messages_path.write_text(bundle.formatted_messages, encoding="utf-8")
    return summary_path, messages_path


def register_handlers(client: TelegramClient, state: RunState) -> None:
    @client.on(events.NewMessage(pattern=SUMMARIZE_PATTERN))
    async def handle_summarize(event: events.NewMessage.Event) -> None:
        if not event.message.out:
            return
        if state.allowed_chat_ids is not None and event.chat_id not in state.allowed_chat_ids:
            return

        raw_args = event.pattern_match.group(1) or ""
        timeframe_text, custom_prompt = parse_summarize_args(raw_args)
        await handle_summarize_request(
            client,
            event,
            timeframe_text,
            custom_prompt,
            state.summarizer,
            state,
        )


async def handle_summarize_request(
    client: TelegramClient,
    event: events.NewMessage.Event,
    timeframe_text: str,
    custom_prompt: str | None,
    summarizer: SummarizerOptions,
    state: RunState,
) -> None:
    chat = await event.get_chat()
    if not isinstance(chat, (User, Chat, Channel)):
        await event.reply("Unsupported chat type.")
        return

    chat_info = describe_chat(chat)
    status = await event.reply(
        f"{'[DRY RUN] ' if state.dry_run else ''}Generating summary for {timeframe_text}..."
    )

    try:
        bundle = await summarize_chat(
            client,
            chat,
            timeframe_text,
            custom_prompt,
            summarizer,
        )
    except ValueError as exc:
        await status.delete()
        await event.reply(str(exc))
        return
    except NoMessagesError:
        await status.delete()
        await event.reply("No messages found in the specified timeframe.")
        return
    except RPCError as exc:
        await status.delete()
        log.error("telegram_error", error=str(exc), chat_id=chat_info.id)
        await event.reply(f"Telegram error: {exc}")
        return
    except Exception as exc:
        await status.delete()
        log.error("summarize_error", error=str(exc), chat_id=chat_info.id, exc_info=True)
        await event.reply(_format_generation_error(exc))
        return

    await status.delete()
    if state.dry_run:
        summary_path, messages_path = save_summary_bundle(
            DRY_RUN_DIR,
            chat_info,
            timeframe_text,
            bundle,
        )
        await event.respond(
            "[DRY RUN] Saved to:\n"
            f"- Summary: `{summary_path}`\n"
            f"- Messages: `{messages_path}`"
        )
        return

    for chunk in split_message(bundle.summary):
        await event.respond(chunk)


def _format_generation_error(exc: Exception) -> str:
    message = str(exc)
    lowered = message.lower()
    if "quota" in lowered or "rate" in lowered:
        return "Rate limit exceeded. Please try again in a few minutes."
    return f"Error generating summary: {message}"


async def choose_chat_scope(client: TelegramClient) -> set[int] | None:
    dialogs = await get_dialogs(client)
    by_label = {dialog.label: dialog for dialog in dialogs}
    choice = await questionary.autocomplete(
        "Listen to which chat? (type to filter):",
        choices=[ALL_CHATS_LABEL, *by_label],
        match_middle=True,
        validate=lambda value: value in by_label or value == ALL_CHATS_LABEL or "Please select from the list",
    ).ask_async()

    if choice is None:
        return set()
    if choice == ALL_CHATS_LABEL:
        return None
    return {by_label[choice].id}


async def run_client(
    dry_run: bool = False,
    summarizer: SummarizerOptions | None = None,
) -> None:
    state = RunState(
        dry_run=dry_run,
        summarizer=summarizer or SummarizerOptions("claude-code-cli", settings.claude_model),
    )
    client = create_client(state)
    await client.start()

    me = await client.get_me()
    log.info("client_started", user_id=me.id, username=me.username, dry_run=dry_run)

    selected_chat_ids = await choose_chat_scope(client)
    if selected_chat_ids == set():
        print("Cancelled.")
        await client.disconnect()
        return

    state.allowed_chat_ids = selected_chat_ids
    if selected_chat_ids is None:
        print("Listening to all chats.")
    else:
        dialog = next(dialog for dialog in await get_dialogs(client) if dialog.id in selected_chat_ids)
        print(f"Listening to: {dialog.name}")

    if dry_run:
        print("Dry run mode: summaries are written to dry_runs/.")
    print("Send /summarize, /summarize 3D, or /summarize 3D focus on tools.")
    print("Press Ctrl+C to stop.")
    await client.run_until_disconnected()
