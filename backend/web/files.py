"""Authenticated static files and journal attachments."""
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_safe


@require_GET
def health(request):
    return HttpResponse('journal-ready', content_type='text/plain')


def serve_file(root, name, *, attachment=False):
    if any(c in name for c in ('\\', ':', '\x00')) or any(
        not part or part.startswith('.') or part.endswith((' ', '.')) for part in name.split('/')
    ):
        raise Http404
    try:
        root = Path(root).resolve()
        target = (root / name).resolve(strict=True)
        if not target.is_relative_to(root) or not target.is_file():
            raise Http404
        stream = target.open('rb')
    except (ValueError, OSError):
        raise Http404
    if attachment:
        return FileResponse(stream, as_attachment=True, content_type='application/octet-stream',
                            headers={'Content-Security-Policy': "default-src 'none'; sandbox"})
    return FileResponse(stream)


@require_safe
@ensure_csrf_cookie
def index(request):
    return serve_file(settings.JOURNAL_BUILD, 'index.html')


@require_safe
def asset(request, name):
    if name.lower().endswith('.map'):
        raise Http404
    return serve_file(settings.JOURNAL_BUILD, name)


@require_safe
def attachment(request, name):
    return serve_file(settings.MEDIA_ROOT, name, attachment=True)
