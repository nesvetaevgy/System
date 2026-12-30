"""Access control for one local Django process behind the two journal gateways."""
from base64 import b64encode
from functools import lru_cache
from pathlib import Path
import re
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, get_hasher
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseNotFound, JsonResponse
from django.middleware.csrf import rotate_token
from django.shortcuts import redirect, render
from django.utils.cache import add_never_cache_headers
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST


PUBLIC_HOST = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.ngrok-free\.(?:app|dev)')
ADMIN = ('/admin/', '/static/admin/', '/static/django_jsonform/')
DESKTOP_ONLY = {'/interface/dnevnik', '/interface/yandex_export', '/interface/catalog_access',
                '/interface/change_catalog', '/interface/backup', '/interface/materials', '/interface/performance',
                '/interface/programs', '/interface/analysis', '/interface/graph_analysis', '/interface/ktp'}
SESSION_AGE = 8 * 60 * 60
MAX_ATTEMPTS = 5
WINDOW = 60


def password_hash():
    try:
        encoded = Path(settings.JOURNAL_PASSWORD_FILE).read_text(encoding='ascii').strip()
        hasher = get_hasher()
        if not encoded.startswith(hasher.algorithm + '$') or len(encoded) > 512:
            return ''
        decoded = hasher.decode(encoded)
        if 'iterations' in decoded and not 0 < decoded['iterations'] <= hasher.iterations:
            return ''
        return encoded
    except (OSError, ValueError, AssertionError, OverflowError):
        return ''


def session_key(token):
    return 'journal:session:' + token


def gateway(request):
    """The loopback proxy replaces all X-Journal-* headers, including on port 80."""
    mode = request.headers.get('X-Journal-Gateway', '')
    if mode not in ('', 'local', 'public'):
        return HttpResponseNotFound()
    request.public_journal = mode == 'public'
    path = request.path_info
    if mode and path.startswith(ADMIN):
        return HttpResponseNotFound()
    if request.public_journal:
        host = request.headers.get('X-Journal-Host', '')
        if not PUBLIC_HOST.fullmatch(host) or request.headers.get('X-Journal-Scheme') != 'https':
            return HttpResponseNotFound()
        if path in DESKTOP_ONLY:
            return HttpResponseNotFound()
        # Keep local CSRF_TRUSTED_ORIGINS out of the public gateway.
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and request.headers.get('Origin') != 'https://' + host:
            return HttpResponse(status=403)
        request.META['HTTP_HOST'] = host
    else:
        host = request.get_host().split(':')[0].rstrip('.').lower()
        if any(host == suffix[1:] or host.endswith(suffix) for suffix in settings.JOURNAL_TUNNEL_SUFFIXES):
            return HttpResponse(status=400)
        request.META.pop('HTTP_X_JOURNAL_SCHEME', None)
    return None


def journal_access(get_response):
    def middleware(request):
        denied = gateway(request)
        if denied is not None:
            return denied
        path = request.path_info
        if path.startswith(ADMIN) or path == '/health/':
            return get_response(request)

        encoded = password_hash()
        name = '__Host-journal' if request.public_journal else 'journal'
        request.journal_cookie = name
        request.journal_hash = encoded
        # A password change invalidates every active cookie without a database migration.
        request.journal_salt = request.get_host() + ':' + encoded
        token = request.get_signed_cookie(name, default='', salt=request.journal_salt, max_age=SESSION_AGE)
        request.journal_token = token if encoded and token and cache.get(session_key(token)) else ''
        if path in ('/login/', '/logout/') or request.journal_token:
            response = get_response(request)
        elif path == '/':
            response = redirect('/login/')
        else:
            response = JsonResponse({'ok': False, 'error': 'Войдите в журнал.'}, status=401)
        add_never_cache_headers(response)
        if request.public_journal and settings.CSRF_COOKIE_NAME in response.cookies:
            response.cookies[settings.CSRF_COOKIE_NAME]['secure'] = True
        return response
    return middleware


def allowed_attempt(public):
    # Separate budgets make the desktop login independent of tunnel traffic.
    key = f'journal:attempts:{public}'
    if cache.add(key, 1, WINDOW):
        return True
    try:
        return cache.incr(key) <= MAX_ATTEMPTS
    except ValueError:  # The window expired between add and incr.
        return cache.add(key, 1, WINDOW)


@lru_cache(maxsize=1)
def journal_icon():
    # Only the public brand image is needed before authentication.
    path = settings.BASE_DIR.parent / 'frontend' / 'src' / 'static' / 'journal98.svg'
    return 'data:image/svg+xml;base64,' + b64encode(path.read_bytes()).decode('ascii') if path.is_file() else ''


def login_page(request, error='', status=200):
    return render(request, 'journal/login.html', {'icon': journal_icon(), 'error': error}, status=status)


@sensitive_post_parameters('password')
@require_http_methods(['GET', 'POST'])
def login(request):
    if request.journal_token:
        return redirect('/')
    if request.method == 'GET':
        return login_page(request)
    if not allowed_attempt(request.public_journal):
        response = login_page(request, 'Слишком много попыток. Попробуйте через минуту.', 429)
        response['Retry-After'] = str(WINDOW)
        return response
    password = request.POST.get('password', '')
    try:
        valid = request.journal_hash and 0 < len(password) <= 256 and check_password(password, request.journal_hash)
    except (ValueError, AssertionError, OverflowError):
        valid = False
    if not valid:
        return login_page(request, 'Не удалось войти. Проверьте пароль.', 401)
    cache.delete(f'journal:attempts:{request.public_journal}')
    rotate_token(request)
    token = secrets.token_urlsafe(32)
    cache.set(session_key(token), True, SESSION_AGE)
    response = redirect('/')
    response.set_signed_cookie(
        request.journal_cookie, token, salt=request.journal_salt, max_age=SESSION_AGE,
        secure=request.public_journal, httponly=True, samesite='Strict',
    )
    return response


@require_POST
def logout(request):
    if request.journal_token:
        cache.delete(session_key(request.journal_token))
        cache.delete('catalog:' + request.journal_token)
    rotate_token(request)
    response = redirect('/login/')
    response.delete_cookie(request.journal_cookie, samesite='Strict')
    return response
