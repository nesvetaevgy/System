from pathlib import Path
import secrets
from tempfile import TemporaryDirectory, TemporaryFile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import FileResponse, JsonResponse
from django.utils.crypto import constant_time_compare
from django.views.decorators.http import require_POST

from data import backups
from .catalog import grant_key


@require_POST
def backup(request):
    if not request.journal_token or (request.public_journal and request.POST.get("action") != "save"):
        raise PermissionDenied
    grant = cache.get(grant_key(request))
    user = get_user_model().objects.filter(pk=grant[0], is_active=True, is_staff=True,
                                           is_superuser=True).first() if grant else None
    if not user or not constant_time_compare(user.get_session_auth_hash(), grant[1]):
        return JsonResponse({'login': True, 'error': 'Нужна учётная запись администратора Django.'}, status=403)
    state = settings.STATE_DIR
    media = Path(settings.MEDIA_ROOT)
    action = request.POST.get('action')
    live = connection.connection
    if action == 'save':
        out = TemporaryFile()
        try:
            name = backups.create(live, media, out)
            with TemporaryDirectory() as tmp:
                backups.unpack(live, out, Path(tmp))
            out.seek(0)
            return FileResponse(out, as_attachment=True, filename=name, content_type='application/zip')
        except Exception:
            out.close()
            return JsonResponse({'error': 'Копия не создана. Проверьте вложения, размер и свободное место.'}, status=400)

    if action not in ('preview', 'restore') or 'archive' not in request.FILES:
        return JsonResponse({'error': 'Выберите ZIP с резервной копией.'}, status=400)
    base = state / '.journal-backups'
    key = 'restore:' + request.journal_token
    try:
        base.mkdir(mode=0o700, exist_ok=True)
        with TemporaryDirectory(dir=base) as tmp:
            root = Path(tmp)
            date, signature = backups.unpack(live, request.FILES['archive'], root)
            if action == 'preview':
                ticket = secrets.token_urlsafe(32)
                cache.set(key, (user.pk, signature, ticket), 300)
                return JsonResponse({'date': date.isoformat(), 'ticket': ticket})
            expected = cache.get(key)
            cache.delete(key)
            if expected != (user.pk, signature, request.POST.get('ticket')):
                return JsonResponse({'error': 'Выберите архив заново и подтвердите замену.'}, status=409)
            backups.require(Path(connection.settings_dict['NAME']) == state / 'db.sqlite3')
            backups.require(media == state / 'mediafiles')
            backups.restore(live, state, root, connection.close)
            cache.clear()
            return JsonResponse({'ok': True})
    except Exception:
        return JsonResponse({'error': 'Ошибка проверки или восстановления. Проверьте архив этой установки, '
                                      'версию Журнала и свободное место.'}, status=400)
