# services/export_service.py — Формирование файла экспорта переписки.
# Поддерживает .txt и .md, UTF-8, имена авторов и имена прикреплённых файлов.
# Сами файлы не выгружаются — только их имена.
import re
from datetime import datetime
from urllib.parse import quote

from config import settings
from models import Chat, Message

EXPORT_FORMATS = ("txt", "md")

EMPTY_CHAT_MESSAGE = "Чат пуст - нечего экспортировать"
EXPORT_LIMIT_MESSAGE = (
    "Объём переписки превышает лимит экспорта (10 МБ). "
    "Выгрузите чат частями или обратитесь к администратору"
)
EXPORT_FAILED_MESSAGE = "Не удалось сформировать файл, попробуйте ещё раз"


class ExportError(Exception):
    """Ошибка экспорта, текст которой показывается пользователю."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def _format_dt(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else "—"


def _author_label(message: Message, include_names: bool) -> str:
    if message.role == "assistant":
        return "Ассистент"
    if include_names and message.user:
        return message.user.email
    return "Пользователь"


def _unique_authors(messages: list[Message]) -> list[str]:
    authors: list[str] = []
    for message in messages:
        if message.role == "assistant":
            name = "Ассистент"
        elif message.user:
            name = message.user.email
        else:
            name = "Пользователь"
        if name not in authors:
            authors.append(name)
    return authors


def _build_txt(
    chat: Chat,
    messages: list[Message],
    include_names: bool,
    include_files: bool,
    exported_at: datetime,
) -> str:
    lines = [
        f"Чат: {chat.title}",
        f"Тип: {'Командный' if chat.type == 'team' else 'Личный'} чат",
        f"Экспортировано: {exported_at.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Сообщений: {len(messages)}",
    ]
    if include_names:
        lines.append(f"Участники: {', '.join(_unique_authors(messages))}")
    lines.extend(["", "=" * 60, ""])

    for message in messages:
        author = _author_label(message, include_names)
        lines.append(f"[{_format_dt(message.created_at)}] {author}:")
        lines.append(message.content or "")
        if include_files and message.file_name:
            lines.append(f"[Прикреплённый файл: {message.file_name}]")
        lines.extend(["", "-" * 60, ""])

    return "\n".join(lines).rstrip() + "\n"


def _build_md(
    chat: Chat,
    messages: list[Message],
    include_names: bool,
    include_files: bool,
    exported_at: datetime,
) -> str:
    lines = [
        f"# {chat.title}",
        "",
        f"- **Тип:** {'Командный' if chat.type == 'team' else 'Личный'} чат",
        f"- **Экспортировано:** {exported_at.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **Сообщений:** {len(messages)}",
    ]
    if include_names:
        lines.append(f"- **Участники:** {', '.join(_unique_authors(messages))}")
    lines.extend(["", "---", ""])

    for message in messages:
        author = _author_label(message, include_names)
        lines.append(f"## {author} — {_format_dt(message.created_at)}")
        lines.append("")
        lines.append(message.content or "")
        if include_files and message.file_name:
            lines.extend(["", f"**Прикреплённый файл:** `{message.file_name}`"])
        lines.extend(["", "---", ""])

    return "\n".join(lines).rstrip() + "\n"


def build_export(
    chat: Chat,
    messages: list[Message],
    fmt: str,
    include_names: bool,
    include_files: bool,
) -> bytes:
    """Собирает содержимое экспорта и проверяет лимит 10 МБ."""
    if not messages:
        raise ExportError(EMPTY_CHAT_MESSAGE)

    fmt = (fmt or "txt").lower().lstrip(".")
    if fmt not in EXPORT_FORMATS:
        raise ExportError(EXPORT_FAILED_MESSAGE)

    exported_at = datetime.now()
    if fmt == "md":
        text = _build_md(chat, messages, include_names, include_files, exported_at)
    else:
        text = _build_txt(chat, messages, include_names, include_files, exported_at)

    data = text.encode("utf-8")
    if len(data) > settings.MAX_EXPORT_SIZE:
        raise ExportError(EXPORT_LIMIT_MESSAGE)
    return data


def make_export_filename(chat_title: str, fmt: str) -> str:
    """<название_чата>_<YYYY-MM-DD_HH-mm>.<txt|md>"""
    safe_title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", chat_title or "")
    safe_title = safe_title[:80].strip(" .")
    if not safe_title:
        safe_title = "chat"
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    return f"{safe_title}_{timestamp}.{fmt}"


def content_disposition(filename: str) -> str:
    """Корректный Content-Disposition для русских имён файлов."""
    fallback = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
    if not fallback or fallback in (".", ".."):
        fallback = "chat_export"
    try:
        filename.encode("ascii")
        return f'attachment; filename="{filename}"'
    except UnicodeEncodeError:
        return (
            f'attachment; filename="{fallback}"; '
            f"filename*=UTF-8''{quote(filename, safe='')}"
        )


def media_type_for(fmt: str) -> str:
    return "text/markdown; charset=utf-8" if fmt == "md" else "text/plain; charset=utf-8"
