from dataclasses import dataclass

from telethon import TelegramClient
from telethon.tl.types import Channel, Chat, User
from telethon.utils import get_display_name

TelegramDialogEntity = User | Chat | Channel


@dataclass(frozen=True, slots=True)
class ChatInfo:
    id: int
    name: str
    kind: str


@dataclass(frozen=True, slots=True)
class DialogOption:
    id: int
    name: str
    kind: str
    entity: TelegramDialogEntity

    @property
    def label(self) -> str:
        icons = {
            "private": "\U0001f464",
            "group": "\U0001f465",
            "supergroup": "\U0001f465",
            "channel": "\U0001f4e2",
        }
        fallback = "\U0001f4ac"
        return f"{icons.get(self.kind, fallback)} {self.name}"


async def get_dialogs(client: TelegramClient) -> list[DialogOption]:
    dialogs: list[DialogOption] = []
    async for dialog in client.iter_dialogs():
        entity = dialog.entity
        if isinstance(entity, (User, Chat, Channel)):
            info = describe_chat(entity)
            dialogs.append(
                DialogOption(
                    id=dialog.id,
                    name=info.name,
                    kind=info.kind,
                    entity=entity,
                )
            )
    return dialogs


def describe_chat(entity: TelegramDialogEntity) -> ChatInfo:
    if isinstance(entity, User):
        name = get_display_name(entity)
        if entity.username:
            name = f"{name} (@{entity.username})" if name else f"@{entity.username}"
        return ChatInfo(id=entity.id, name=name or f"User {entity.id}", kind="private")
    if isinstance(entity, Channel):
        kind = "channel" if entity.broadcast else "supergroup"
        return ChatInfo(id=entity.id, name=entity.title, kind=kind)
    return ChatInfo(id=entity.id, name=entity.title, kind="group")
