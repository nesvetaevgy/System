"""One Waitress process shares a single SQLite database and media directory."""
from threading import Condition

from django.conf import settings
from django.db import connections
from django.http import JsonResponse

from data.backups import recover


def database_gate(get_response):
    condition = Condition()
    active = 0
    exclusive = False
    ready = False

    def middleware(request):
        nonlocal active, exclusive, ready
        if request.path_info == '/health/' or request.path_info.startswith('/static/'):
            return get_response(request)
        backup = request.path_info == '/interface/backup'
        with condition:
            if exclusive or (backup and active):
                return JsonResponse({'error': 'Журнал занят. Повторите через несколько секунд.'}, status=503)
            if not ready:
                recover(settings.STATE_DIR)
                ready = True
            active += 1
            exclusive = backup
        try:
            return get_response(request)
        finally:
            # Close request-local handles before another thread can replace the database.
            with condition:
                connections.close_all()
                active -= 1
                if backup:
                    ready = False
                    exclusive = False

    return middleware
