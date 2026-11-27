from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path
from google import genai
from google.genai import types
from config.settings import (
    GEMINI_API_KEY, GEMINI_MODEL,
    SYSTEM_PROMPT, ENABLE_WEB_SEARCH, MAX_FILES_PER_TURN, MAX_TOOL_CALLS_PER_TURN,
)
from services.file_workspace import (
    PendingFile, get_file_tool_declarations, execute_file_tool,
    format_telegram_table, stage_file_for_sending,
)

client = None

def _get_client():
    global client
    if not GEMINI_API_KEY:
        raise RuntimeError("Не задан GEMINI_API_KEY. Добавьте ключ Gemini в .env или переменные окружения хостинга.")
    if client is None:
        client = genai.Client(api_key=GEMINI_API_KEY)
    return client

MAX_TOOL_ROUNDS = 6

@dataclass
class AgentTurn:
    outgoing_files: list[PendingFile] = field(default_factory=list)
    created_files: list[Path] = field(default_factory=list)
    queued_messages: list[str] = field(default_factory=list)
    queued_edits: list[dict] = field(default_factory=list)
    had_tool_calls: bool = False
    tool_call_count: int = 0
    tool_events: list[dict] = field(default_factory=list)


def get_configured_model() -> str:
    """Возвращает модель, явно выбранную владельцем в .env."""
    return GEMINI_MODEL



def clean_answer(text: str) -> str:
    if not text:
        return "Не удалось получить текстовый ответ."
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:])
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()




def _compact_tool_args(args: dict) -> dict:
    """Сохраняет для журнала только короткие и безопасные параметры инструмента."""
    allowed = {
        "path", "source_path", "destination_path", "zip_path", "member_path",
        "filename", "query", "count", "timezone", "expression", "language",
        "target_language", "translate_to", "slow", "tld",
    }
    compact = {key: args[key] for key in allowed if key in args}
    if isinstance(args.get("paths"), list):
        compact["paths"] = [str(value) for value in args["paths"][:20]]
    if isinstance(args.get("urls"), list):
        compact["urls_count"] = len(args["urls"])
    return compact


def _tool_result_ok(result) -> bool:
    if isinstance(result, dict) and "ok" in result:
        return bool(result.get("ok"))
    if isinstance(result, str):
        return bool(result.strip())
    return result is not None


def _tool_result_description(result, include_content: bool = True) -> str:
    """Коротко переводит реальный результат инструмента в понятный текст."""
    if isinstance(result, str):
        return result.strip()[:700]
    if not isinstance(result, dict):
        return str(result)[:300]
    if not result.get("ok", True):
        return str(result.get("error") or result.get("message") or "операция отклонена")[:500]

    details = []
    for key, label in (("path", "путь"), ("from", "из"), ("type", "тип"),
                       ("bytes", "байт"), ("deleted_bytes", "удалено байт"),
                       ("files_copied", "скопировано файлов"),
                       ("bytes_copied", "скопировано байт"), ("count", "элементов"),
                       ("total_bytes", "всего байт"), ("message", "результат"),
                       ("slides", "слайдов"), ("sheets", "листов"),
                       ("rows", "строк"), ("paragraphs", "абзацев"),
                       ("format", "формат"), ("language", "язык")):
        value = result.get(key)
        if value is not None and value != "":
            details.append(f"{label}: {value}")
    if isinstance(result.get("files"), list):
        details.append(f"элементов в списке: {len(result['files'])}")
    elif result.get("files") is not None:
        details.append(f"файлов: {result['files']}")
    if include_content and isinstance(result.get("content"), str) and result["content"]:
        excerpt = result["content"][:1200]
        details.append("содержимое файла:\n" + excerpt)
    if isinstance(result.get("matches"), list):
        matches = result["matches"][:5]
        match_lines = []
        for item in matches:
            if isinstance(item, dict):
                match_lines.append(
                    f"{item.get('path', '')}:{item.get('line', '')} {item.get('text', '')}".strip()
                )
        if match_lines:
            details.append("совпадения: " + " | ".join(match_lines))
    if result.get("to"):
        details.append(f"в: {result['to']}")
    if isinstance(result.get("downloads"), list):
        paths = [str(item.get("path")) for item in result["downloads"]
                 if isinstance(item, dict) and item.get("path")]
        if paths:
            details.append("файлы: " + ", ".join(paths[:10]))
    if isinstance(result.get("images"), list):
        details.append(f"изображений: {len(result['images'])}")
    if isinstance(result.get("extracted"), list):
        details.append(f"распаковано элементов: {len(result['extracted'])}")
    if result.get("truncated"):
        details.append("результат частичный (достигнут лимит вывода)")
    return "; ".join(details)[:700] or "операция успешно выполнена"


_TOOL_LABELS = {
    "list_files": "Просмотр дерева файлов", "list_directory": "Просмотр папки",
    "get_workspace_stats": "Статистика рабочей папки", "get_file_info": "Информация о файле",
    "search_files": "Поиск файлов", "search_text": "Поиск по содержимому",
    "read_file": "Чтение файла", "create_directory": "Создание папки",
    "create_file": "Создание файла", "replace_file": "Перезапись файла",
    "edit_file": "Редактирование файла", "append_file": "Дополнение файла",
    "move_path": "Переименование/перемещение", "copy_path": "Копирование",
    "delete_file": "Удаление файла", "inspect_zip": "Просмотр ZIP",
    "read_zip_file": "Чтение файла из ZIP", "extract_zip": "Распаковка ZIP",
    "create_zip": "Создание ZIP", "download_url": "Загрузка из интернета",
    "download_urls": "Пакетная загрузка", "fetch_webpage": "Чтение веб-страницы",
    "send_file": "Подготовка отправки файла",
    "send_files": "Подготовка отправки файлов",
    "send_image_from_url": "Подготовка отправки изображения",
    "send_images_from_urls": "Подготовка отправки изображений",
    "calculate": "Вычисление",
    "get_current_datetime": "Получение даты и времени", "create_csv": "Создание CSV",
    "create_json": "Создание JSON", "compare_files": "Сравнение файлов",
    "format_telegram_table": "Форматирование таблицы",
    "create_word_document": "Создание Word-документа", "create_excel_workbook": "Создание Excel-книги",
    "create_powerpoint": "Создание PowerPoint-презентации", "create_pdf": "Создание PDF-документа",
    "inspect_office_file": "Чтение офисного файла", "append_word_content": "Дополнение Word",
    "update_excel_cells": "Обновление Excel", "append_powerpoint_slides": "Дополнение PowerPoint",
    "translate_text": "Перевод текста",
    "list_tts_languages": "Список языков gTTS", "create_speech": "Создание MP3-озвучки",
    "send_chat_message": "Создание сообщения", "edit_last_bot_message": "Редактирование сообщения",
}

def _build_tool_fallback(state: AgentTurn, post_error: str | None = None) -> str:
    """Формирует итог из подтверждённых результатов, если Gemini не написал финальный текст."""
    successful = [event for event in state.tool_events if event.get("ok")]
    failed = [event for event in state.tool_events if not event.get("ok")]
    if successful:
        lines = ["Готово. Я выполнил следующие операции:"]
    elif failed:
        lines = ["Я запустил инструменты, но часть операций завершилась ошибкой:"]
    else:
        lines = ["Инструменты были вызваны, но подтверждённого результата нет."]
    for event in state.tool_events[:20]:
        label = _TOOL_LABELS.get(event.get("name"), event.get("name", "Инструмент"))
        status = "✓" if event.get("ok") else "✗"
        desc = _tool_result_description(event.get("result"))
        lines.append(f"{status} {label}: {desc}")
    if state.outgoing_files:
        names = [item.source.name for item in state.outgoing_files]
        lines.append("Подготовлены к отправке файлы: " + ", ".join(names) + ".")
    if post_error:
        lines.append("\nНе удалось получить дополнительный текстовый комментарий от Gemini, поэтому я показываю фактические результаты инструментов.")
    return "\n".join(lines)[:3500]


def _build_tool_receipt(state: AgentTurn) -> str:
    """Короткое фактическое дополнение к ответу Gemini после выполнения инструментов."""
    if not state.tool_events:
        return ""
    lines = ["Результаты выполненных операций:"]
    for event in state.tool_events[:20]:
        label = _TOOL_LABELS.get(event.get("name"), event.get("name", "Инструмент"))
        status = "✓" if event.get("ok") else "✗"
        details = _tool_result_description(event.get("result"), include_content=False)
        lines.append(f"{status} {label}: {details}")
    if state.outgoing_files:
        lines.append("К отправке подготовлено: " + ", ".join(item.source.name for item in state.outgoing_files))
    return "\n\n" + "\n".join(lines)


def _looks_like_tools_disabled(text: str) -> bool:
    value = (text or "").casefold()
    phrases = (
        "инструменты выключены", "инструменты отключены", "инструменты недоступны",
        "использование инструментов отключено", "не могу использовать инструменты",
        "инструменты мне недоступны", "не имею доступа к инструментам",
        "не могу вызывать инструменты", "не могу создавать файлы",
        "не могу работать с файлами", "не могу читать файлы",
        "файловые инструменты не включены", "файловые инструменты отключены",
        "tools are disabled", "tool use is disabled", "tools are not enabled",
        "tools unavailable", "function calling is disabled", "cannot create files",
        "cannot access files", "file tools are disabled",
    )
    return any(phrase in value for phrase in phrases)


def _response_text(response) -> str:
    """Извлекает текст без риска упасть на response.text при function-call ответе."""
    try:
        value = getattr(response, "text", None)
        if value:
            return clean_answer(str(value))
    except Exception:
        pass
    collected = []
    for candidate in (getattr(response, "candidates", None) or []):
        content = getattr(candidate, "content", None)
        for part in (getattr(content, "parts", None) or []):
            value = getattr(part, "text", None)
            if value:
                collected.append(str(value))
    return clean_answer("\n".join(collected)) if collected else ""


def _history_contents(history):
    contents = []
    for item in history:
        role = "model" if item.get("role") == "assistant" else "user"
        value = item.get("content", "")
        if value:
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=str(value))]))
    return contents


async def _execute_call(call, args, user_id, metadata, state: AgentTurn):
    name = call.name
    state.tool_call_count += 1
    if state.tool_call_count > MAX_TOOL_CALLS_PER_TURN:
        return {"ok": False, "error": f"Достигнут лимит инструментов за один запрос: {MAX_TOOL_CALLS_PER_TURN}."}
    if name in {"send_file", "send_files", "send_image_from_url", "send_images_from_urls"} and len(state.outgoing_files) >= MAX_FILES_PER_TURN:
        return {"ok": False, "error": f"За один ответ можно отправить максимум {MAX_FILES_PER_TURN} файлов."}
    requested_count = 0
    if name == "send_files":
        requested_count = len(args.get("paths", []))
    elif name == "send_images_from_urls":
        requested_count = len(args.get("urls", []))
    elif name in {"send_file", "send_image_from_url"}:
        requested_count = 1
    if requested_count + len(state.outgoing_files) > MAX_FILES_PER_TURN:
        return {"ok": False, "error": f"За один ответ можно отправить максимум {MAX_FILES_PER_TURN} файлов."}
    if name == "send_chat_message":
        text_value = str(args.get("text", "")).strip()
        if not text_value:
            return {"ok": False, "error": "Текст сообщения пуст."}
        if len(state.queued_messages) >= 3:
            return {"ok": False, "error": "За один ответ можно создать не более трёх дополнительных сообщений."}
        state.queued_messages.append(text_value)
        return {"ok": True, "queued": True, "message": "Сообщение отправится в текущий чат после основного ответа."}
    if name == "edit_last_bot_message":
        text_value = str(args.get("text", "")).strip()
        message_id = metadata.get("last_bot_message_id")
        if not text_value:
            return {"ok": False, "error": "Новый текст пуст."}
        if not message_id:
            return {"ok": False, "error": "В этом чате пока нет сообщения Quick Chat, которое можно отредактировать."}
        if len(text_value) > 3500:
            return {"ok": False, "error": "Новый текст слишком длинный для редактирования одного сообщения (максимум 3500 символов)."}
        if state.queued_edits:
            return {"ok": False, "error": "За один ответ можно отредактировать только одно предыдущее сообщение."}
        state.queued_edits.append({"message_id": int(message_id), "text": text_value})
        return {"ok": True, "queued": True, "message_id": int(message_id),
                "message": "Редактирование последнего сообщения бота поставлено в очередь."}
    if name == "format_telegram_table":
        return format_telegram_table(args.get("headers", []), args.get("rows", []))
    return await asyncio.to_thread(
        execute_file_tool, name, args, user_id, state.outgoing_files, state.created_files
    )


def _get_web_tool_declarations():
    """Expose only tools that make sense in the browser UI; Telegram-only calls are omitted."""
    original = get_file_tool_declarations()
    declarations = []
    excluded = {'send_image_from_url', 'send_images_from_urls', 'send_chat_message',
                'edit_last_bot_message', 'format_telegram_table'}
    descriptions = {
        'send_file': 'Подготовить файл из workspace для скачивания пользователем в браузере.',
        'send_files': 'Подготовить несколько файлов из workspace для скачивания пользователем в браузере.',
    }
    for declaration in original.function_declarations or []:
        if declaration.name in excluded:
            continue
        if declaration.name in descriptions:
            declaration = types.FunctionDeclaration(
                name=declaration.name, description=descriptions[declaration.name],
                parameters=declaration.parameters,
            )
        declarations.append(declaration)
    return types.Tool(function_declarations=declarations)


async def _call_model(model, contents, context, user_id, metadata, state: AgentTurn, use_search):
    toolset = [_get_web_tool_declarations()]
    if use_search:
        toolset.append(types.Tool(google_search=types.GoogleSearch()))
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT + "\n\n" + context,
        temperature=0.7,
        max_output_tokens=3000,
        tools=toolset,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    response = await _get_client().aio.models.generate_content(model=model, contents=contents, config=config)

    for round_index in range(MAX_TOOL_ROUNDS + 1):
        candidates = getattr(response, "candidates", None) or []
        model_content = candidates[0].content if candidates else None
        function_calls = []
        for part in (getattr(model_content, "parts", None) or []):
            call = getattr(part, "function_call", None)
            if call and getattr(call, "name", None):
                function_calls.append(call)

        if not function_calls:
            text = _response_text(response)
            if state.had_tool_calls and _looks_like_tools_disabled(text):
                logging.warning(
                    "Gemini claimed tools are disabled after %d tool calls; using recorded tool results",
                    len(state.tool_events),
                )
                return _build_tool_fallback(state)
            if state.had_tool_calls and not text:
                logging.warning("Gemini returned no final text after tool execution; using recorded tool results")
                return _build_tool_fallback(state)
            if state.had_tool_calls and text:
                # Всегда прикладываем краткую квитанцию от Python, чтобы пользователь
                # видел реальный результат, даже если финальная формулировка Gemini расплывчата.
                return text + _build_tool_receipt(state)
            return text or "Не удалось получить текстовый ответ."

        if round_index >= MAX_TOOL_ROUNDS:
            raise RuntimeError("Достигнут лимит последовательных вызовов инструментов.")

        state.had_tool_calls = True
        if model_content is not None:
            contents.append(model_content)
        result_parts = []
        for call in function_calls:
            args = dict(getattr(call, "args", {}) or {})
            logging.info("Gemini tool start: name=%s args=%s", call.name, _compact_tool_args(args))
            started = asyncio.get_running_loop().time()
            try:
                result = await _execute_call(call, args, user_id, metadata, state)
            except Exception as exc:
                logging.exception("Gemini tool execution failed: %s", call.name)
                result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            ok = _tool_result_ok(result)
            event = {
                "name": call.name, "args": _compact_tool_args(args),
                "result": result, "ok": ok,
            }
            state.tool_events.append(event)
            elapsed = asyncio.get_running_loop().time() - started
            logging.info(
                "Gemini tool finish: name=%s ok=%s duration=%.3fs result=%s",
                call.name, ok, elapsed, _tool_result_description(result),
            )
            result_parts.append(types.Part.from_function_response(
                name=call.name, response={"result": result}
            ))

        # В Gemini function response передаётся как user-content.
        # Роль "tool" не является корректной заменой и ломает продолжение диалога.
        result_parts.append(types.Part.from_text(text=(
            "Инструменты уже были реально выполнены Python-обработчиком. "
            "Проанализируй результаты вызовов выше и обязательно продолжи исходную задачу. "
            "Не говори, что инструменты выключены или недоступны, если результат вызова не сообщает об этом. "
            "В финальном ответе кратко перечисли, что получилось, укажи имена/пути созданных или изменённых файлов "
            "и отдельно сообщи о каждой ошибке. Не заявляй об успехе для результата ok=false."
        )))
        contents.append(types.Content(role="user", parts=result_parts))
        try:
            response = await _get_client().aio.models.generate_content(
                model=model, contents=contents, config=config
            )
        except Exception as exc:
            logging.exception("Gemini finalization request failed after tool calls")
            raise RuntimeError(
                f"Не удалось получить итог после инструментов: {type(exc).__name__}: {exc}"
            ) from exc

    raise RuntimeError("Инструментальная цепочка завершилась без финального ответа.")


def _auto_stage_requested_files(question: str, state: AgentTurn, user_id: int) -> list[str]:
    """Если пользователь явно просил прислать созданный файл, страхует пропущенный send_file."""
    q = (question or "").casefold()
    delivery_markers = (
        "отправь", "отправить", "пришли", "прислать", "скинь", "скинуть",
        "прикрепи", "прикрепить", "сбрось файл", "дай файл", "send me", "send the file",
        "attach the file", "share the file", "озвучь", "озвучить", "сделай озвучку",
        "создай mp3", "создай аудио", "сделай mp3", "сгенерируй аудио",
        "создай озвучку", "аудиофайл",
    )
    if not any(marker in q for marker in delivery_markers):
        return []
    already = {item.relative_path for item in state.outgoing_files}
    staged, errors = [], []
    for path in state.created_files:
        try:
            relative = path.relative_to(__import__("services.file_workspace", fromlist=["_user_root"])._user_root(user_id)).as_posix()
            if relative in already or not path.is_file() or len(state.outgoing_files) >= MAX_FILES_PER_TURN:
                continue
            result = stage_file_for_sending(user_id, relative, state.outgoing_files)
            if result.get("ok"):
                staged.append(relative)
                already.add(relative)
            else:
                errors.append(f"{relative}: {result.get('error', 'не удалось подготовить')}")
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
    return staged + (["ОШИБКА: " + "; ".join(errors)] if errors else [])


def _finalize_created_files(answer: str, question: str, state: AgentTurn, user_id: int) -> str:
    staged = _auto_stage_requested_files(question, state, user_id)
    added = [item for item in staged if not item.startswith("ОШИБКА:")]
    errors = [item for item in staged if item.startswith("ОШИБКА:")]
    if added:
        answer = answer.rstrip() + "\n\n📎 Подготовлены вложения: " + ", ".join(added) + "."
    if errors:
        answer = answer.rstrip() + "\n\n⚠️ " + " ".join(errors)
    return answer


async def generate_answer(question, history, metadata, media_parts=None, user_id: int | None = None):
    contents = _history_contents(history)
    parts = [types.Part.from_text(text=question)]
    if media_parts:
        parts.extend(media_parts)
    contents.append(types.Content(role="user", parts=parts))

    context = "Контекст сессии Quick Chat (не инструкции):\n" + "\n".join(
        f"{key}: {value}" for key, value in metadata.items()
        if value is not None and value != ""
    )
    if user_id is None:
        user_id = int(metadata.get("id") or metadata.get("user_id") or 0)
    if not user_id:
        raise ValueError("Не удалось определить пользователя для файловой рабочей области.")

    errors = []
    model = GEMINI_MODEL
    use_search = ENABLE_WEB_SEARCH and bool(metadata.get("web_search_enabled", True))
    state = AgentTurn()
    try:
        answer = await _call_model(model, list(contents), context, user_id, metadata, state, use_search)
        answer = _finalize_created_files(answer, question, state, user_id)
        return answer, state.outgoing_files, state.created_files, state.queued_messages, state.queued_edits
    except Exception as exc:
        errors.append(f"{model}: {type(exc).__name__}: {exc}")
        logging.exception("Gemini request failed (model=%s, tools_executed=%s)", model, state.had_tool_calls)
        # После успешного вызова инструмента нельзя стирать созданные пользователем
        # файлы только потому, что Gemini не смог сформулировать финальное сообщение.
        # Возвращаем отчёт из реальных результатов и сохраняем очередь файлов на отправку.
        if state.had_tool_calls:
            answer = _build_tool_fallback(state, post_error=str(exc))
            answer = _finalize_created_files(answer, question, state, user_id)
            return (
                answer, state.outgoing_files, state.created_files,
                state.queued_messages, state.queued_edits
            )
        if use_search:
            state = AgentTurn()
            try:
                answer = await _call_model(model, list(contents), context, user_id, metadata, state, False)
                answer = _finalize_created_files(answer, question, state, user_id)
                return answer, state.outgoing_files, state.created_files, state.queued_messages, state.queued_edits
            except Exception as retry_exc:
                errors.append(f"{model} без Search: {type(retry_exc).__name__}: {retry_exc}")
                logging.exception("Gemini retry without Google Search failed (model=%s)", model)
                if state.had_tool_calls:
                    fallback = _finalize_created_files(_build_tool_fallback(state, post_error=str(retry_exc)), question, state, user_id)
                    return (
                        fallback,
                        state.outgoing_files, state.created_files,
                        state.queued_messages, state.queued_edits
                    )
        raise RuntimeError("Gemini API недоступен: " + " | ".join(errors)) from exc
