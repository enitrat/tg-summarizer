from dataclasses import dataclass

from .message_fetcher import ProcessedMessage


@dataclass(frozen=True, slots=True)
class MessageStats:
    total_messages: int
    participants: int


def format_messages(messages: list[ProcessedMessage], max_chars: int = 100_000) -> str:
    if not messages:
        return ""

    formatted_parts: list[str] = []
    current_date: str | None = None

    for msg in messages:
        msg_date = msg.timestamp.strftime("%Y-%m-%d")
        if msg_date != current_date:
            current_date = msg_date
            formatted_parts.append(f"\n=== {msg_date} ===\n")

        formatted_parts.append(_format_message(msg))

    result = "\n".join(formatted_parts)
    if len(result) > max_chars:
        truncated = result[-max_chars:]
        first_newline = truncated.find("\n")
        if first_newline > 0:
            truncated = truncated[first_newline + 1 :]
        result = f"[Earlier messages truncated...]\n\n{truncated}"

    return result


def _format_message(msg: ProcessedMessage) -> str:
    timestamp = msg.timestamp.strftime("%H:%M")
    parts = [f"[{timestamp}] {msg.sender_name}:"]

    if msg.is_forwarded and msg.forward_from:
        parts.append(f"  [Forwarded from {msg.forward_from}]")
    if msg.is_reply and msg.reply_to_text:
        reply_preview = msg.reply_to_text.replace("\n", " ")[:100]
        parts.append(f'  [Replying to: "{reply_preview}"]')
    if msg.text:
        parts.append(f"  {msg.text}")
    if msg.media_type:
        media_labels = {
            "photo": "[Photo]",
            "video": "[Video]",
            "audio": "[Audio/Voice]",
            "document": "[Document]",
            "sticker": "[Sticker]",
            "link_preview": "[Link]",
            "other_media": "[Media]",
        }
        parts.append(f"  {media_labels.get(msg.media_type, '[Media]')}")

    return "\n".join(parts)


def collect_message_stats(messages: list[ProcessedMessage]) -> MessageStats:
    unique_senders: set[int] = set()
    for message in messages:
        unique_senders.add(message.sender_id)
    return MessageStats(
        total_messages=len(messages),
        participants=len(unique_senders),
    )
