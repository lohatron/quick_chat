import hashlib, ipaddress, re
from django.core.cache import cache
from django.conf import settings
from pathlib import Path
from services.file_workspace import _user_root, _safe_path, workspace_usage

ALLOWED_UPLOAD_EXT = {'.txt','.md','.py','.json','.csv','.yaml','.yml','.toml','.ini','.log','.html','.css','.js','.ts','.xml','.sql','.pdf','.docx','.xlsx','.pptx','.png','.jpg','.jpeg','.webp','.gif','.mp3','.wav','.mp4'}

def client_ip(request):
    raw = request.META.get('REMOTE_ADDR', '')
    try: return str(ipaddress.ip_address(raw))
    except ValueError: return 'unknown'


def rate_limited(key, limit, window):
    count = cache.get(key, 0)
    if count >= limit: return True
    try: cache.add(key, 0, timeout=window); cache.incr(key)
    except ValueError: cache.set(key, count + 1, timeout=window)
    return False

def record_security_event(user, event, ip, detail=''):
    from .models import SecurityEvent
    digest = hashlib.sha256((ip or 'unknown').encode()).hexdigest()
    SecurityEvent.objects.create(user=user if getattr(user,'is_authenticated',False) else None, event=event, ip_hash=digest, detail=(detail or '')[:240])

def save_user_upload(user_id, uploaded):
    name = Path(uploaded.name.replace('\\','/')).name
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_UPLOAD_EXT: raise ValueError('Этот тип файла не разрешён для загрузки.')
    if uploaded.size <= 0 or uploaded.size > settings.MAX_UPLOAD_MB * 1024 * 1024: raise ValueError(f'Размер одного файла должен быть до {settings.MAX_UPLOAD_MB} МБ.')
    usage = workspace_usage(int(user_id))
    if usage['used'] + uploaded.size > settings.MAX_WORKSPACE_TOTAL_BYTES: raise ValueError(f'Достигнут общий лимит рабочего пространства {settings.MAX_WORKSPACE_TOTAL_MB} МБ.')
    safe_name = re.sub(r'[^\w.() -]+','_',name,flags=re.UNICODE).strip(' .')[:100] or 'upload'+suffix
    folder = 'uploads'
    root = _user_root(int(user_id))
    (root/folder).mkdir(exist_ok=True)
    counter = 1
    filename = safe_name
    while (root/folder/filename).exists():
        stem = Path(safe_name).stem[:80]; filename = f'{stem}_{counter}{suffix}'; counter += 1
    rel = f'{folder}/{filename}'
    target = _safe_path(int(user_id), rel, create_parent=True)
    with target.open('xb') as out:
        for chunk in uploaded.chunks(): out.write(chunk)
    return rel

def workspace_items(user_id):
    root = _user_root(int(user_id)); rows=[]
    for p in sorted(root.rglob('*'), key=lambda x:x.as_posix().casefold()):
        if p.is_symlink() or not p.is_file(): continue
        try:
            resolved=p.resolve();
            if root not in resolved.parents: continue
            rows.append({'path':resolved.relative_to(root).as_posix(),'name':p.name,'size':p.stat().st_size,'updated':p.stat().st_mtime})
        except OSError: continue
        if len(rows)>=250: break
    return rows

def first_text_from_file(user_id, rel):
    path = _safe_path(int(user_id), rel)
    suffix = path.suffix.lower()
    if suffix in {'.txt','.md','.py','.json','.csv','.yaml','.yml','.toml','.ini','.log','.html','.css','.js','.ts','.xml','.sql'}:
        return path.read_text(encoding='utf-8-sig', errors='replace')[:20000]
    if suffix == '.pdf':
        from pypdf import PdfReader
        reader=PdfReader(str(path)); return '\n'.join((page.extract_text() or '') for page in reader.pages[:30])[:20000]
    if suffix in {'.docx','.xlsx','.pptx'}:
        from services.office import inspect_office_file
        result=inspect_office_file(int(user_id), rel)
        if result.get('ok'): return str(result.get('content') or result.get('text') or result)[:20000]
        return result.get('error','Не удалось прочитать файл.')
    return ''
