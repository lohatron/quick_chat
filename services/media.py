from io import BytesIO
from google.genai import types
from config.settings import MAX_MEDIA_BYTES

SUPPORTED_PREFIXES = ("image/", "audio/", "video/")
SUPPORTED_EXACT = {"application/pdf", "text/plain", "text/csv"}

def get_media_descriptor(message):
    if message.photo:
        photo = message.photo[-1]
        return photo, "image/jpeg", f"фото, {photo.width}x{photo.height}"
    if message.document:
        doc = message.document
        mime = doc.mime_type or "application/octet-stream"
        return doc, mime, f"документ {doc.file_name or 'без имени'} ({mime})"
    if message.video:
        item = message.video
        return item, item.mime_type or "video/mp4", "видео"
    if message.animation:
        item = message.animation
        return item, item.mime_type or "video/mp4", "анимация"
    if message.audio:
        item = message.audio
        return item, item.mime_type or "audio/mpeg", f"аудио {item.file_name or ''}".strip()
    if message.voice:
        item = message.voice
        return item, item.mime_type or "audio/ogg", "голосовое сообщение"
    if message.video_note:
        item = message.video_note
        return item, "video/mp4", "видеосообщение-кружок"
    if message.sticker and not message.sticker.is_animated and not message.sticker.is_video:
        item = message.sticker
        return item, "image/webp", "стикер"
    return None

async def download_as_gemini_part(bot, message):
    descriptor = get_media_descriptor(message)
    if not descriptor:
        return None, None
    item, mime_type, description = descriptor

    if getattr(item, "file_size", None) and item.file_size > MAX_MEDIA_BYTES:
        raise ValueError(f"Файл слишком большой. Лимит: {MAX_MEDIA_BYTES // (1024*1024)} МБ.")
    if not (mime_type.startswith(SUPPORTED_PREFIXES) or mime_type in SUPPORTED_EXACT):
        raise ValueError(f"Формат {mime_type} пока не поддерживается для анализа.")

    file = await bot.get_file(item.file_id)
    buffer = BytesIO()
    await bot.download_file(file.file_path, destination=buffer)
    data = buffer.getvalue()
    if len(data) > MAX_MEDIA_BYTES:
        raise ValueError(f"Файл превышает лимит {MAX_MEDIA_BYTES // (1024*1024)} МБ.")

    part = types.Part.from_bytes(data=data, mime_type=mime_type)
    return part, description
