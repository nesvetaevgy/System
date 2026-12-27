"""Routes for the local journal and the Django administration site."""
from pathlib import Path

from django.apps import apps
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

from . import access, files


urlpatterns = [
    path('health/', files.health),
    path('login/', access.login),
    path('logout/', access.logout),
    path('', files.index),
    path('mediafiles/<path:name>', files.attachment),
    re_path(r'^(?P<name>favicon\.png|static/(?:js|css|media)/.+)$', files.asset),
    path('admin/', admin.site.urls),
    path('interface/', include('interface.urls')),
]

# The local admin uses port 8000 directly. Serve only its two asset directories.
for label in ('admin', 'django_jsonform'):
    assets = Path(apps.get_app_config(label).path) / 'static' / label
    urlpatterns.append(path(f'static/{label}/<path:path>', serve, {'document_root': assets}))
