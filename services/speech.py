"""Перевод текста и синтез речи через gTTS."""
from __future__ import annotations

from typing import Any

from services.office import _save_bytes


def list_tts_languages(query: str = "") -> dict[str, Any]:
    try:
        from gtts.lang import tts_langs
        languages = tts_langs()
        query = (query or "").strip().casefold()
        items = [
            {"code": code, "name": name}
            for code, name in languages.items()
            if not query or query in code.casefold() or query in name.casefold()
        ]
        return {"ok": True, "count": len(items), "languages": items[:100]}
    except ImportError:
        return {"ok": False, "error": "Не установлен gTTS. Выполни pip install -r requirements.txt."}


def translate_text(text: str, target_language: str, source_language: str = "auto") -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip() or len(text) > 4500:
        return {"ok": False, "error": "Текст перевода должен содержать от 1 до 4500 символов."}
    if not target_language or len(target_language) > 40:
        return {"ok": False, "error": "Укажи язык назначения, например ru, en или uz."}
    try:
        from deep_translator import GoogleTranslator
        translator = GoogleTranslator(source=source_language or "auto", target=target_language)
        result = translator.translate(text)
        if not result:
            return {"ok": False, "error": "Сервис перевода вернул пустой результат."}
        return {"ok": True, "source_language": source_language or "auto",
                "target_language": target_language, "translated_text": result}
    except ImportError:
        return {"ok": False, "error": "Не установлен deep-translator. Выполни pip install -r requirements.txt."}
    except Exception as exc:
        return {"ok": False, "error": f"Ошибка перевода: {type(exc).__name__}: {exc}"}


def create_speech(user_id: int, path: str, text: str, language: str = "ru",
                  slow: bool = False, tld: str = "com", translate_to: str = "") -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip() or len(text) > 4500:
        return {"ok": False, "error": "Текст для озвучки должен содержать от 1 до 4500 символов."}
    if not path.lower().endswith(".mp3"):
        return {"ok": False, "error": "Для озвучки укажи имя файла с расширением .mp3."}
    final_text = text
    translated = False
    if translate_to:
        translated_result = translate_text(text, translate_to)
        if not translated_result.get("ok"):
            return translated_result
        final_text = translated_result["translated_text"]
        language = translate_to
        translated = True
    try:
        from gtts import gTTS
        from gtts.lang import tts_langs
        if language not in tts_langs():
            return {"ok": False, "error": f"Язык {language!r} не найден в списке gTTS. Используй list_tts_languages."}
        audio = gTTS(text=final_text, lang=language, slow=bool(slow), tld=(tld or "com"))
        from io import BytesIO
        buffer = BytesIO()
        audio.write_to_fp(buffer)
        result = _save_bytes(user_id, path, buffer.getvalue())
        if result.get("ok"):
            result.update({"language": language, "slow": bool(slow), "translated": translated,
                           "text_characters": len(final_text), "format": "MP3"})
        return result
    except ImportError:
        return {"ok": False, "error": "Не установлен gTTS. Выполни pip install -r requirements.txt."}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось создать озвучку: {type(exc).__name__}: {exc}"}
