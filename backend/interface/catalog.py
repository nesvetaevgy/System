from json import loads

from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.http import JsonResponse
from django.utils.crypto import constant_time_compare
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from data.catalog import change
from web.access import allowed_attempt


def grant_key(request):
    return 'catalog:' + request.journal_token


@sensitive_post_parameters('password')
@require_POST
def catalog_access(request, export_only=False):
    if (request.public_journal and not export_only) or not request.journal_token:
        raise PermissionDenied
    if not allowed_attempt('catalog'):
        return JsonResponse({'error': 'Повторите вход через минуту.'}, status=429)
    user = authenticate(request, username=request.POST.get('username'), password=request.POST.get('password'))
    if not user or not user.is_staff or not user.is_active or (export_only and not user.is_superuser):
        return JsonResponse({'error': 'Проверьте учётную запись Django.'}, status=403)
    cache.set(grant_key(request), (user.pk, user.get_session_auth_hash()), 900)
    return JsonResponse({'ok': True})


@require_POST
def change_catalog(request):
    if request.public_journal or not request.journal_token:
        raise PermissionDenied
    user = request.user
    grant = cache.get(grant_key(request))
    if grant:
        user = get_user_model().objects.filter(pk=grant[0]).first()
        if user and not constant_time_compare(user.get_session_auth_hash(), grant[1]):
            user = None
    if not user or not user.is_authenticated:
        return JsonResponse({'login': True}, status=403)
    try:
        return JsonResponse({'ok': True, 'result': change(user, loads(request.body))})
    except PermissionDenied:
        return JsonResponse({'error': 'Недостаточно прав для этого действия.'}, status=403)
    except ValidationError as error:
        return JsonResponse({'error': error.messages[0]}, status=400)
    except (ValueError, IntegrityError, TypeError):
        return JsonResponse({'error': 'Проверьте данные и обновите список.'}, status=400)
