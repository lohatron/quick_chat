# Quick Chat Web — Django + DaisyUI

Полноценная веб-переработка Quick Chat. Приложение использует Django, вход через Google и GitHub, приватные беседы, Gemini с Google Search grounding, файловые инструменты и Office-функции из исходного проекта.

## Что важно перед запуском

- Беседы, файлы и настройки изолированы по аккаунту. Для доступа к чату требуется вход через Google или GitHub; локальная регистрация и пароль отключены.
- Веб-сервер больше не запускает Telegram Long Polling. Это отдельное Django-приложение, поэтому на Render оно работает как обычный Web Service и слушает `PORT`.
- Ключи Gemini не включены. Добавьте `GEMINI_API_KEY` и `GEMINI_MODEL` в `.env` локально или в Environment Variables хостинга.
- Live-проверку последних выпусков Django, DaisyUI и Google GenAI SDK при подготовке архива выполнить не удалось: веб-поиск в этой сессии недоступен. Диапазоны зависимостей указаны в `requirements.txt`; перед публичным развёртыванием проверьте обновления и security advisories.
- Основные компоненты DaisyUI/Tailwind и Lucide загружаются с CDN. Страницы входа и OAuth-подтверждения дополнительно используют локальный CSS-файл `static/css/quickchat-auth.css`, поэтому их ключевое оформление не зависит от CDN.

## Установка локально

Нужен Python 3.10+ (рекомендуется 3.11+).

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux/macOS:
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Заполните в `.env` (для OAuth нужны также Client ID и Client Secret Google/GitHub):

```env
DJANGO_SECRET_KEY=длинная-случайная-строка
DJANGO_DEBUG=true
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
GEMINI_API_KEY=ваш-ключ
GEMINI_MODEL=ID-модели-доступной-вашему-ключу
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
ENABLE_WEB_SEARCH=true
```

Создайте таблицы и администратора:

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py check
python manage.py test
python manage.py runserver
```

Откройте `http://localhost:8000`. Используйте именно `localhost` и не переключайтесь на `127.0.0.1` во время OAuth-проверки, иначе адрес callback не совпадёт. Админ-панель: `/admin/`.

### Настройка входа через Google и GitHub

Важно: в настройках Django включён режим `SOCIALACCOUNT_ONLY`, поэтому для совместимости с django-allauth задано `ACCOUNT_EMAIL_VERIFICATION = 'none'`. Это отключает отдельную проверку email в Quick Chat; подтверждение личности выполняет сам Google или GitHub.

Кнопка провайдера активна только когда в `.env` или Environment Variables заданы обе переменные этого провайдера: Client ID и Client Secret. После изменения переменных перезапусти локальный сервер или выполни новый deploy/restart на хостинге.


1. В Google Cloud Console создай OAuth Client ID типа **Web application**. В Authorized JavaScript origins добавь `http://localhost:8000`, а в Authorized redirect URIs — `https://ТВОЙ-ДОМЕН/accounts/google/login/callback/` (локально: `http://localhost:8000/accounts/google/login/callback/`).
2. В GitHub Developer Settings создай **OAuth App**. Authorization callback URL: `https://ТВОЙ-ДОМЕН/accounts/github/login/callback/` (локально: `http://localhost:8000/accounts/github/login/callback/`).
3. Скопируй Client ID и Client Secret в `.env` или Environment Variables хостинга: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`.
4. Выполни `python manage.py migrate`, затем открой `/accounts/login/`.

OAuth credentials нельзя публиковать в GitHub. Вход создаёт локальный профиль Quick Chat после возврата от провайдера. Пароль Google/GitHub приложению не передаётся. Callback URL должен совпадать с адресом в настройках провайдера буквально.

Если кнопка Google или GitHub отображается как неактивная, соответствующие Client ID/Client Secret не заданы в окружении приложения. Если кнопка активна, но провайдер возвращает ошибку `redirect_uri_mismatch` или `redirect_uri is not associated`, проверь Callback URL и домен: для Google — Authorized redirect URI, для GitHub — Authorization callback URL. После изменения переменных на Render перезапусти сервис. Страница подтверждения «Продолжить» перед переходом к провайдеру является штатной защитой Allauth; теперь она оформлена в стиле Quick Chat.

## Развёртывание на Render

Создайте **Web Service**, подключите репозиторий GitHub и укажите:

- Build command: `pip install -r requirements.txt && python manage.py collectstatic --noinput`
- Start command: `python manage.py migrate && gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120`

Environment Variables:

- `DJANGO_SECRET_KEY` — уникальный секрет.
- `DJANGO_DEBUG=false`
- `DJANGO_ALLOWED_HOSTS=your-service.onrender.com`
- `DJANGO_CSRF_TRUSTED_ORIGINS=https://your-service.onrender.com`
- `COOKIE_SECURE=true`
- `GEMINI_API_KEY`, `GEMINI_MODEL`
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`
- `ENABLE_WEB_SEARCH=true`
- `ADS_ENABLED=false`
- `DATABASE_URL` — рекомендуется PostgreSQL для production.

Для production не полагайтесь на локальную SQLite и временную файловую систему бесплатного Web Service. Используйте PostgreSQL и постоянный диск или объектное хранилище для пользовательских файлов. Без persistent storage локальная БД, загруженные файлы и `workspace/` могут потеряться при пересоздании инстанса. Бесплатные условия и доступность дисков зависят от текущего тарифа хостинга.

## Основные функции (30+)

1. Вход через Google OAuth 2.0.
2. Вход через GitHub OAuth 2.0.
3. Автоматическое создание локального профиля при первом OAuth-входе.
4. Выход с завершением сессии.
5. Хранение только локальной сессии; пароли Google/GitHub не передаются приложению.
6. Персональный кабинет.
7. Несколько независимых бесед.
8. Серверный лимит бесед на пользователя.
9. Серверный лимит сообщений в беседе.
10. Сохранение истории переписки.
11. Автоматическое название новой беседы по первому сообщению.
12. Переименование беседы.
13. Закрепление и открепление бесед.
14. Архивирование бесед.
15. Восстановление беседы из архива.
16. Удаление беседы с подтверждением.
17. Поиск по названиям бесед.
18. Экспорт беседы в Markdown.
19. Gemini-ответы с сохранением контекста.
20. Google Search grounding, если включён и поддерживается настроенной моделью.
21. Персональная рабочая папка для каждого аккаунта.
22. Ограничение общего объёма файлового пространства.
23. Загрузка нескольких вложений в беседу.
24. Загрузка файлов в менеджер рабочего пространства.
25. Список файлов и поиск по имени/пути.
26. Скачивание файлов с проверкой владельца.
27. Удаление файлов с серверной проверкой пути.
28. Передача изображений, PDF, аудио и видео в модель как вложений.
29. Извлечение текста из PDF и офисных документов.
30. Инструменты создания и редактирования DOCX, XLSX, PPTX и PDF из сохранённого AI-слоя.
31. Инструменты перевода и генерации MP3 из AI-слоя.
32. Инструменты ZIP, CSV, JSON, сравнения и редактирования файлов из AI-слоя.
33. Настройка темы, языка и детализации ответа.
34. Персональное включение/выключение веб-поиска.
35. Страница рекламодателей с приёмом заявок.
36. Управляемые администратором рекламные кампании.
37. Маркировка активных рекламных блоков.
38. Журнал отдельных событий безопасности.
39. Ограничение частоты входа, регистрации, сообщений и заявок.
40. CSRF-защита, безопасные cookie, CSP и защитные HTTP-заголовки.

## Мелкие функции интерфейса (40+)

1. Адаптивная сетка для телефона и компьютера.
2. Боковая навигация кабинета.
3. Быстрый переход в беседы, файлы и настройки.
4. Выпадающее меню аккаунта.
5. Индикаторы статуса через системные иконки.
6. Темная и светлая тема DaisyUI.
7. Системная тема через настройки браузера.
8. Уведомления об успехе и ошибках.
9. Автофокус поля сообщения.
10. Автоматическая высота текстового поля.
11. Счётчик символов сообщения.
12. Горячая клавиша Ctrl/Command+Enter.
13. Быстрые шаблоны запросов.
14. Кнопка прикрепления файлов.
15. Предпросмотр имён вложений до отправки.
16. Ограничение количества вложений в форме.
17. Отображение размера файла.
18. Автоматическая прокрутка к последнему сообщению.
19. Отображение времени каждого сообщения.
20. Раздельное визуальное оформление пользователя и ИИ.
21. Копирование текста ответа.
22. Ссылки на скачивание созданных файлов.
23. Счётчик сообщений в текущей беседе.
24. Индикатор использования хранилища.
25. Полоса заполнения рабочего пространства.
26. Поиск файлов по имени.
27. Отображение относительного пути файла.
28. Отображение размера файла.
29. Подтверждение удаления файла.
30. Подтверждение удаления беседы.
31. Быстрое закрепление беседы.
32. Быстрое архивирование беседы.
33. Форма переименования беседы.
34. Кнопка экспорта истории.
35. Выбор фильтра активных/архивных/всех бесед.
36. Пустое состояние списка бесед с CTA.
37. Карточки функций на стартовой странице.
38. Маркировка рекламных блоков.
39. Ссылки на рекламодателей в навигации.
40. Отдельный экран смены пароля.
41. Отдельные экраны сброса пароля.
42. Валидационные сообщения возле полей.
43. Отображение текущего email.
44. Настройка предпочтительного языка ответа.
45. Настройка краткости/детализации.
46. Показ имени модели/провайдера в интерфейсе беседы.

## Реклама

Интеграция сторонней рекламной сети не подключена: у проекта нет рекламного аккаунта или издательского ID. Вместо этого предусмотрен собственный безопасный контур:

1. Рекламодатель отправляет заявку на `/advertisers/`.
2. Администратор проверяет заявку в `/admin/`.
3. Администратор вручную создаёт `AdCampaign` и включает `active`.
4. Показы появятся только если `ADS_ENABLED=true` и кампания попадает в даты/размещение.

Никаких скриптов рекламной сети, трекеров или автоматической загрузки сторонней рекламы по умолчанию нет.

## Архитектура и безопасность

- `accounts/` — email-only пользовательская модель и настройки.
- `webapp/` — беседы, сообщения, загрузки, рекламные заявки, интерфейс и лимиты.
- `services/` — сохранённые Gemini, файловые и Office-инструменты исходного Quick Chat.
- Файловые операции выполняются в `workspace/<user_id>/`; пути фильтруются и проверяются существующие symlink-компоненты.
- Запрещены запуск shell-команд и исполнение файлов пользователя.
- Секреты читаются из `.env`/переменных хостинга и не хранятся в Git.
- В production установите `DJANGO_DEBUG=false`, свой `DJANGO_SECRET_KEY`, точные hosts/CSRF origins, HTTPS и PostgreSQL.
- Локальный cache rate limit очищается при перезапуске и не разделяется между несколькими инстансами; для кластера замените его на Redis.

## Миграция данных

Старая SQLite-база и Telegram-данные не конвертируются автоматически в web-аккаунты: в Telegram не было email-идентификаторов, поэтому безопасно сопоставить владельцев бесед и файлов нельзя. Эта web-only сборка не включает Telegram-обработчики и старый SQLite-слой. Для переноса пользовательских материалов сначала отдельно проверьте владельца и назначение каждого файла.

---

## Обновление интерфейса и AJAX-чата (19.11.2026)

В этой сборке обновлён пользовательский интерфейс Quick Chat:

- Компактная верхняя панель и выдвижная боковая навигация с недавними беседами.
- Переработанное окно беседы с отдельным логотипом Quick Chat на стартовом экране и у каждого ответа ассистента.
- Более контрастные цвета, адаптивные отступы, карточки с hover-эффектом и шрифты DM Sans, Manrope и JetBrains Mono с системными fallback-шрифтами.
- Отправка сообщений через `fetch`/AJAX: новое сообщение и ответ добавляются в чат без полной перезагрузки страницы; во время запроса отображается индикатор обработки.
- Ответы ассистента отображаются как Markdown. Markdown-таблицы получают оформление таблиц DaisyUI, а безопасный поднабор HTML-компонентов поддерживает `card`, `alert`, `badge`, `stats`, `progress`, `steps`, `table` и `hover-3d`.
- Для вывода ответов используется HTML-санитайзер: скрипты, стили, формы, обработчики событий, iframe и небезопасные URL не разрешаются. Компоненты служат визуальным оформлением и не создают произвольный исполняемый код.
- При первой OAuth-авторизации Allauth автоматически создаёт аккаунт (`SOCIALACCOUNT_AUTO_SIGNUP=True`), после чего Quick Chat создаёт первую беседу и открывает её. При следующих входах открывается последняя активная беседа.

Для Markdown и безопасной очистки HTML добавлены зависимости `Markdown` и `bleach`; после распаковки обновлённой версии установите зависимости заново:

```bash
pip install -r requirements.txt
python manage.py check
python manage.py migrate
python manage.py runserver
```

Пользовательский интерфейс использует внешние CDN для DaisyUI/Tailwind, Lucide и Google Fonts; при отсутствии подключения к интернету эти внешние ресурсы могут не загрузиться. Локальный CSS Quick Chat содержит оформление основных экранов и fallback для ключевых элементов.

Проверка исходников этой сборки: Python-файлы прошли `compileall`. Полный `manage.py check` и Django-тесты в среде сборки не запускались: Django/Allauth отсутствовали, а загрузка пакетов из PyPI была недоступна. Реальная работа OAuth по-прежнему зависит от точных callback URL и Client ID/Secret, заданных владельцем в `.env` и консолях Google/GitHub.

## UI patch v3 (local build)

This archive contains an additional fix for the chat AJAX endpoint and compact menu/notification behavior:

- The chat form now has an explicit conversation URL and JavaScript reads it with `getAttribute('action')`. This avoids the HTMLFormElement `action` named-property collision caused by the hidden input named `action`, which previously generated `/c/<id>/[object HTMLInputElement]`.
- Account and conversation menus use one shared controller: opening one closes the other; outside click and Escape close menus.
- Account actions and conversation actions are grouped into compact popovers.
- Toast notifications now include a close control and automatic dismissal; AJAX error notifications use the same rounded style.
- The application CSS has a global rounded-surface pass for DaisyUI components and custom controls. The only intentionally asymmetric radius is the quote block, to preserve its left accent edge.

Static checks performed for this patch: Python source compilation, Node.js syntax checks for inline scripts in `base.html` and `conversation.html`, ZIP integrity, and a CSS radius audit. Django integration tests and real browser/provider flows still require installing project dependencies and running the application locally.

## Персонализация интерфейса

В настройках профиля доступны темы `dark-orange`, `light-orange`, `midnight`, `graphite`, `forest`, `rose`, `ocean` и `system`. Пользовательские настройки также сохраняют анимации, стеклянные поверхности, компактную плотность интерфейса, отображение времени сообщений, стиль и язык ответов, а также переключатель веб-поиска.

При обновлении существующей базы данных необходимо применить миграции:

```bash
python manage.py migrate
python manage.py collectstatic --noinput
```

`accounts/migrations/0002_visual_preferences.py` переносит прежние темы `dark` и `light` в новые оранжевые варианты и добавляет переключатели оформления.
