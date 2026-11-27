import logging
import mimetypes
import os
import re
from pathlib import Path
from asgiref.sync import async_to_sync
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django.utils import timezone
from django.utils.http import content_disposition_header
from accounts.forms import PreferenceForm
from accounts.models import UserPreference
from .forms import AdvertiserForm
from .models import Conversation, Message
from .utils import (client_ip, rate_limited, record_security_event, save_user_upload,
                    workspace_items, first_text_from_file)
from services.file_workspace import _safe_path, workspace_usage, delete_file


@require_GET
def home(request):
    if request.user.is_authenticated:
        return redirect('continue_chat')
    return render(request, 'home.html')


@require_GET
def register_view(request):
    # Registration is performed only after a successful Google/GitHub OAuth callback.
    return redirect('login')


@require_GET
def login_view(request):
    if request.user.is_authenticated:
        return redirect('continue_chat')
    return render(request, 'auth/login.html')


@require_POST
@login_required
def logout_view(request):
    record_security_event(request.user, 'logout', client_ip(request), 'Выход')
    logout(request)
    messages.success(request, 'Вы вышли из аккаунта.')
    return redirect('home')


@login_required
@require_GET
def dashboard(request):
    # First social login: create and open a starter conversation automatically.
    # Returning users with archived-only conversations are not given extra chats.
    total = Conversation.objects.filter(owner=request.user).count()
    if total == 0:
        first_conversation = Conversation.objects.create(owner=request.user, title='Новая беседа')
        return redirect('conversation', pk=first_conversation.pk)

    query = request.GET.get('q', '').strip()[:100]
    state = request.GET.get('view', 'active')
    qs = Conversation.objects.filter(owner=request.user)
    if state == 'archived':
        qs = qs.filter(archived=True)
    elif state != 'all':
        qs = qs.filter(archived=False)
    if query:
        qs = qs.filter(title__icontains=query)
    conversations = qs[:80]
    active = Conversation.objects.filter(owner=request.user, archived=False).count()
    preference, _ = UserPreference.objects.get_or_create(user=request.user)
    return render(request, 'dashboard.html', {
        'conversations': conversations, 'query': query, 'state': state, 'total': total,
        'active_count': active, 'limit': settings.MAX_CONVERSATIONS, 'preference': preference,
    })

@login_required
@require_GET
def continue_chat(request):
    """Open the last active conversation after login, creating one when needed."""
    convo = Conversation.objects.filter(owner=request.user, archived=False).order_by('-updated_at').first()
    if convo is None:
        count = Conversation.objects.filter(owner=request.user).count()
        if count < settings.MAX_CONVERSATIONS:
            convo = Conversation.objects.create(owner=request.user, title='Новая беседа')
        else:
            convo = Conversation.objects.filter(owner=request.user).order_by('-updated_at').first()
    return redirect('conversation', pk=convo.pk)


@login_required
@require_POST
def conversation_create(request):
    count = Conversation.objects.filter(owner=request.user).count()
    if count >= settings.MAX_CONVERSATIONS:
        messages.error(request, f'Достигнут лимит бесед: {settings.MAX_CONVERSATIONS}. Удалите одну из старых бесед.')
        return redirect('dashboard')
    title = (request.POST.get('title') or 'Новая беседа').strip()[:120]
    convo = Conversation.objects.create(owner=request.user, title=title or 'Новая беседа')
    return redirect('conversation', pk=convo.pk)


def _owned_conversation(user, pk):
    return get_object_or_404(Conversation, pk=pk, owner=user)


def _get_media_part(uploaded):
    # Images and PDFs are passed as inline content to Gemini. Office and text files are extracted locally.
    from google.genai import types
    mime = uploaded.content_type or mimetypes.guess_type(uploaded.name)[0] or 'application/octet-stream'
    data = uploaded.read()
    uploaded.seek(0)
    if mime.startswith(('image/','audio/','video/')) or mime == 'application/pdf':
        return types.Part.from_bytes(data=data, mime_type=mime)
    return None


def _collect_new_files(user_id, created_files, pending_files):
    found=[]; root=(Path('workspace')/str(int(user_id))).resolve()
    for item in created_files or []:
        try:
            path=Path(item).resolve()
            if root in path.parents and path.is_file():
                rel=path.relative_to(root).as_posix()
                found.append({'path':rel,'name':path.name,'size':path.stat().st_size})
        except (OSError, ValueError): pass
    for item in pending_files or []:
        try:
            source=Path(item.source).resolve()
            if root in source.parents and source.is_file():
                rel=source.relative_to(root).as_posix()
                found.append({'path':rel,'name':source.name,'size':source.stat().st_size})
            try: Path(item.path).unlink(missing_ok=True)
            except OSError: pass
        except (OSError, ValueError): pass
    unique={x['path']:x for x in found}
    return list(unique.values())[:20]


def _wants_ajax(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')


def _chat_validation_error(request, pk, message, status=400):
    if _wants_ajax(request):
        return JsonResponse({'ok': False, 'error': message}, status=status)
    messages.error(request, message)
    return redirect('conversation', pk=pk)


@login_required
@require_http_methods(['GET', 'POST'])
def conversation_view(request, pk):
    convo = _owned_conversation(request.user, pk)
    if request.method == 'POST':
        action = request.POST.get('action', 'send')
        if action == 'delete':
            convo.delete()
            messages.success(request, 'Беседа удалена.')
            return redirect('dashboard')
        if action == 'archive':
            convo.archived = not convo.archived
            convo.save(update_fields=['archived', 'updated_at'])
            messages.success(request, 'Беседа перемещена в архив.' if convo.archived else 'Беседа восстановлена.')
            return redirect('conversation', pk=pk)
        if action == 'pin':
            convo.pinned = not convo.pinned
            convo.save(update_fields=['pinned', 'updated_at'])
            return redirect('conversation', pk=pk)
        if action == 'rename':
            title = (request.POST.get('title') or '').strip()[:120]
            if title:
                convo.title = title
                convo.save(update_fields=['title', 'updated_at'])
            if _wants_ajax(request):
                return JsonResponse({'ok': True, 'title': convo.title})
            return redirect('conversation', pk=pk)
        if action == 'send':
            if rate_limited(f'chat:{request.user.pk}', 12, 60):
                return _chat_validation_error(request, pk, 'Слишком частые запросы. Подождите минуту.', 429)

            question = (request.POST.get('message') or '').strip()
            uploads = request.FILES.getlist('attachments')
            if len(uploads) > 5:
                return _chat_validation_error(request, pk, 'За один запрос можно прикрепить не более 5 файлов.')
            if not question and not uploads:
                return _chat_validation_error(request, pk, 'Введите сообщение или прикрепите файл.')
            if len(question) > settings.MAX_MESSAGE_LENGTH:
                return _chat_validation_error(request, pk, f'Сообщение слишком длинное. Лимит: {settings.MAX_MESSAGE_LENGTH} символов.')
            if convo.messages.count() + 2 > settings.MAX_MESSAGES_PER_CONVERSATION:
                return _chat_validation_error(request, pk, f'Достигнут лимит сообщений в беседе: {settings.MAX_MESSAGES_PER_CONVERSATION}. Создайте новую беседу.', 409)

            saved = []
            media_parts = []
            file_context = []
            try:
                for uploaded in uploads:
                    rel = save_user_upload(request.user.pk, uploaded)
                    saved.append({'path': rel, 'name': Path(rel).name, 'size': uploaded.size})
                    part = _get_media_part(uploaded)
                    if part is not None:
                        media_parts.append(part)
                    else:
                        extracted = first_text_from_file(request.user.pk, rel)
                        if extracted:
                            file_context.append(f'Содержимое вложения {rel}:\n{extracted[:15000]}')
            except Exception:
                logging.exception('Quick Chat upload failed for user_id=%s', request.user.pk)
                return _chat_validation_error(request, pk, 'Не удалось сохранить вложение. Проверьте формат и размер файла.')

            user_text = question or 'Проанализируй прикреплённый файл.'
            if saved:
                user_text += '\n\nПрикреплённые файлы: ' + ', '.join(x['path'] for x in saved)
            if file_context:
                user_text += '\n\n' + '\n\n'.join(file_context)
            if not question and not file_context and not media_parts:
                user_text += ' Вложение сохранено в рабочем пространстве, но формат не был автоматически разобран.'

            history = [
                {'role': m.role, 'content': m.content}
                for m in convo.messages.filter(role__in=['user', 'assistant']).order_by('-created_at')[:settings.MAX_HISTORY]
            ][::-1]
            user_message = Message.objects.create(
                conversation=convo,
                role='user',
                content=(question or 'Проанализируй прикреплённый файл.'),
                attachments=saved,
            )
            response_messages = [user_message]

            preference, _ = UserPreference.objects.get_or_create(user=request.user)
            style = {
                'concise': 'Отвечай кратко и по делу.',
                'balanced': 'Используй сбалансированную детализацию.',
                'detailed': 'Давай подробные объяснения и структурируй ответ.',
            }.get(preference.response_style, '')
            prompt = user_text + (f'\n\nПредпочтение по стилю ответа: {style}' if style else '')
            if preference.preferred_language and preference.preferred_language != 'auto':
                prompt += f'\nЯзык ответа: {preference.preferred_language}.'
            metadata = {
                'id': request.user.pk,
                'user_id': request.user.pk,
                'source': 'Quick Chat Web',
                'web_search_enabled': preference.web_search,
            }
            try:
                from services.gemini import generate_answer
                if not settings.GEMINI_API_KEY or not settings.GEMINI_MODEL:
                    raise RuntimeError('Не настроены GEMINI_API_KEY и/или GEMINI_MODEL.')
                answer, pending, created, queued_messages, queued_edits = async_to_sync(generate_answer)(
                    prompt, history, metadata, media_parts=media_parts, user_id=request.user.pk
                )
                attachments = _collect_new_files(request.user.pk, created, pending)
                response_messages.append(Message.objects.create(
                    conversation=convo, role='assistant', content=answer, attachments=attachments
                ))
                available_slots = max(0, settings.MAX_MESSAGES_PER_CONVERSATION - convo.messages.count())
                for extra in queued_messages[:min(3, available_slots)]:
                    response_messages.append(Message.objects.create(
                        conversation=convo, role='assistant', content=extra
                    ))
                if convo.title == 'Новая беседа' and question:
                    convo.title = re.sub(r'\s+', ' ', question)[:58].strip() or 'Новая беседа'
                convo.updated_at = timezone.now()
                convo.save(update_fields=['title', 'updated_at'])
            except Exception as exc:
                logging.exception('Quick Chat web AI request failed for user_id=%s', request.user.pk)
                if not settings.GEMINI_API_KEY:
                    public_error = 'Не настроен GEMINI_API_KEY. Добавьте ключ Gemini в переменные окружения сервера.'
                elif not settings.GEMINI_MODEL:
                    public_error = 'Не настроен GEMINI_MODEL. Укажите доступный ID модели в переменных окружения.'
                else:
                    public_error = 'Сервис ИИ не смог обработать запрос. Проверьте логи приложения и настройки Gemini.'
                response_messages.append(Message.objects.create(
                    conversation=convo, role='assistant', content=public_error
                ))
                convo.updated_at = timezone.now()
                convo.save(update_fields=['updated_at'])
                record_security_event(request.user, 'ai_error', client_ip(request), type(exc).__name__)

            if _wants_ajax(request):
                fragments = [
                    render_to_string('partials/chat_message.html', {'item': item}, request=request)
                    for item in response_messages
                ]
                return JsonResponse({
                    'ok': True,
                    'html': ''.join(fragments),
                    'title': convo.title,
                    'message_count': convo.messages.count(),
                })
            return redirect('conversation', pk=pk)

    msgs = convo.messages.all()[:settings.MAX_MESSAGES_PER_CONVERSATION]
    preference, _ = UserPreference.objects.get_or_create(user=request.user)
    usage = workspace_usage(int(request.user.pk))
    return render(request, 'conversation.html', {
        'conversation': convo,
        'chat_messages': msgs,
        'preference': preference,
        'usage': usage,
        'max_messages': settings.MAX_MESSAGES_PER_CONVERSATION,
        'message_count': convo.messages.count(),
        'model_name': settings.GEMINI_MODEL or 'не настроена',
        'max_message_length': settings.MAX_MESSAGE_LENGTH,
        'max_upload_mb': settings.MAX_UPLOAD_MB,
    })

@login_required
@require_GET
def export_conversation(request, pk):
    convo=_owned_conversation(request.user,pk)
    lines=[f'# {convo.title}', f'Экспорт Quick Chat · {convo.created_at:%Y-%m-%d %H:%M}', '']
    for msg in convo.messages.all():
        who={'user':'Пользователь','assistant':'Quick Chat','system':'Система'}.get(msg.role,msg.role)
        lines.extend([f'## {who} · {msg.created_at:%Y-%m-%d %H:%M}',msg.content,''])
        for file in msg.attachments or []:
            lines.append(f'Вложение: {file.get("path", file.get("name","file"))}')
    response=HttpResponse('\n'.join(lines),content_type='text/markdown; charset=utf-8')
    response['Content-Disposition']=f'attachment; filename="quick-chat-{pk}.md"'
    return response


@login_required
@require_GET
def files_view(request):
    items=workspace_items(request.user.pk); usage=workspace_usage(request.user.pk)
    query=request.GET.get('q','').strip().casefold()
    if query: items=[i for i in items if query in i['name'].casefold() or query in i['path'].casefold()]
    return render(request,'files.html',{'items':items,'usage':usage,'query':query})


@login_required
@require_POST
def file_upload_view(request):
    uploads=request.FILES.getlist('files')
    if len(uploads) > 10:
        messages.error(request,'За одну загрузку можно выбрать не более 10 файлов.')
        return redirect('files')
    errors=[]; count=0
    for upload in uploads:
        try: save_user_upload(request.user.pk,upload); count+=1
        except Exception as exc: errors.append(f'{upload.name}: {exc}')
    if count: messages.success(request,f'Загружено файлов: {count}.')
    if errors: messages.error(request,'; '.join(errors)[:500])
    return redirect('files')


@login_required
@require_GET
def file_download_view(request, path):
    try: target=_safe_path(request.user.pk,path)
    except Exception: raise Http404
    if not target.is_file(): raise Http404
    content_type=mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
    response=FileResponse(target.open('rb'),content_type=content_type)
    response['Content-Disposition']=content_disposition_header(True, target.name)
    response['X-Content-Type-Options']='nosniff'
    return response


@login_required
@require_POST
def file_delete_view(request):
    path=(request.POST.get('path') or '').strip()
    try: result=delete_file(request.user.pk,path)
    except Exception as exc: result={'ok':False,'error':str(exc)}
    if result.get('ok'): messages.success(request,'Файл удалён.')
    else: messages.error(request,result.get('error','Не удалось удалить файл.'))
    return redirect('files')


@login_required
@require_http_methods(['GET','POST'])
def settings_view(request):
    preference,_=UserPreference.objects.get_or_create(user=request.user)
    if request.method=='POST':
        form=PreferenceForm(request.POST,instance=preference)
        if form.is_valid():
            form.save(); messages.success(request,'Настройки сохранены.'); return redirect('settings')
    else: form=PreferenceForm(instance=preference)
    usage=workspace_usage(request.user.pk)
    return render(request,'settings.html',{'form':form,'usage':usage})


@require_http_methods(['GET','POST'])
def advertisers_view(request):
    if request.method=='POST':
        if rate_limited('advertiser:'+client_ip(request),4,3600):
            messages.error(request,'Слишком много заявок с этого соединения. Попробуйте позже.')
            return redirect('advertisers')
        form=AdvertiserForm(request.POST)
        if form.is_valid():
            form.save(); record_security_event(request.user,'advertiser_request',client_ip(request),'Заявка рекламодателя')
            messages.success(request,'Заявка отправлена. Команда Quick Chat рассмотрит её отдельно.')
            return redirect('advertisers')
    else: form=AdvertiserForm()
    return render(request,'advertisers.html',{'form':form})

