from dataclasses import dataclass
from datetime import datetime, timezone

from telethon import TelegramClient
from telethon.errors import RPCError
from telethon.hints import EntityLike
from telethon.tl.types import (
    Channel,
    Chat,
    Message,
    MessageMediaDocument,
    MessageMediaPhoto,
    MessageMediaWebPage,
    User,
)
from telethon.utils import get_display_name

from .config import settings


@dataclass(frozen=True, slots=True)
class ProcessedMessage:
    id: int
    timestamp: datetime
    sender_name: str
    sender_id: int
    text: str
    is_reply: bool
    reply_to_text: str | None
    media_type: str | None
    is_forwarded: bool
    forward_from: str | None


async def fetch_messages_in_timeframe(
    client: TelegramClient,
    chat: EntityLike,
    start_date: datetime,
) -> list[ProcessedMessage]:
    messages: list[ProcessedMessage] = []
    sender_cache: dict[int, str] = {}

    async for msg in client.iter_messages(
        chat,
        limit=settings.message_fetch_limit,
        reverse=False,
    ):
        if normalize_datetime(msg.date) < start_date:
            break
        if not isinstance(msg, Message) or msg.action is not None:
            continue
        if not msg.text and not msg.media:
            continue

        messages.append(await _process_message(client, chat, msg, sender_cache))

    return list(reversed(messages))


def normalize_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def _process_message(
    client: TelegramClient,
    chat: EntityLike,
    msg: Message,
    sender_cache: dict[int, str],
) -> ProcessedMessage:
    sender_name = await _get_sender_name(client, msg, sender_cache)
    media_type = _get_media_type(msg)
    reply_to_text = await _get_reply_preview(client, chat, msg.reply_to_msg_id)
    forward_from = await _get_forward_source(client, msg, sender_cache)

    return ProcessedMessage(
        id=msg.id,
        timestamp=normalize_datetime(msg.date),
        sender_name=sender_name,
        sender_id=msg.sender_id or 0,
        text=msg.text or "",
        is_reply=msg.reply_to_msg_id is not None,
        reply_to_text=reply_to_text,
        media_type=media_type,
        is_forwarded=msg.forward is not None,
        forward_from=forward_from,
    )


async def _get_sender_name(
    client: TelegramClient,
    msg: Message,
    cache: dict[int, str],
) -> str:
    if msg.sender_id is None:
        return "Unknown"
    return await _get_entity_name(client, msg.sender_id, cache)


async def _get_entity_name(
    client: TelegramClient,
    entity_id: int,
    cache: dict[int, str],
) -> str:
    if entity_id in cache:
        return cache[entity_id]

    try:
        entity = await client.get_entity(entity_id)
        if isinstance(entity, User):
            name = entity.username or get_display_name(entity) or f"User {entity_id}"
        elif isinstance(entity, (Channel, Chat)):
            name = entity.title or f"Chat {entity_id}"
        else:
            name = f"User {entity_id}"
        cache[entity_id] = name.strip()
        return cache[entity_id]
    except RPCError:
        return f"User {entity_id}"


async def _get_reply_preview(
    client: TelegramClient,
    chat: EntityLike,
    reply_to_msg_id: int | None,
) -> str | None:
    if reply_to_msg_id is None:
        return None

    try:
        reply = await client.get_messages(chat, ids=reply_to_msg_id)
    except RPCError:
        return None

    if reply is None or not reply.text:
        return None
    text = reply.text[:200]
    return text if len(reply.text) <= 200 else f"{text}..."


async def _get_forward_source(
    client: TelegramClient,
    msg: Message,
    cache: dict[int, str],
) -> str | None:
    if msg.forward is None:
        return None
    if msg.forward.from_name:
        return msg.forward.from_name
    if msg.forward.sender_id:
        return await _get_entity_name(client, msg.forward.sender_id, cache)
    return None


def _get_media_type(msg: Message) -> str | None:
    if not msg.media:
        return None

    if isinstance(msg.media, MessageMediaPhoto):
        return "photo"
    if isinstance(msg.media, MessageMediaDocument):
        doc = msg.media.document
        if doc:
            for attr in doc.attributes:
                attr_type = type(attr).__name__
                if "Video" in attr_type:
                    return "video"
                if "Audio" in attr_type:
                    return "audio"
                if "Sticker" in attr_type:
                    return "sticker"
        return "document"
    if isinstance(msg.media, MessageMediaWebPage):
        return "link_preview"

    return "other_media"
