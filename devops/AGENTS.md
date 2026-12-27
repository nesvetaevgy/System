# DevOps · тестовый запуск на Windows

Работай из корня проекта в PowerShell. Область работы ограничена `frontend/`, `backend/` и `devops/`. Следуй корневому AGENTS.md и инструкциям изменяемых каталогов. Изменения и передачу на проверку выполняй только из ветки `devops`.

## Перед запуском

```powershell
if ((git branch --show-current) -ne 'devops') { throw 'Нужна ветка devops' }
git status --short
git rev-parse HEAD
Get-PSDrive -Name (Get-Location).Drive.Name | Select-Object Free
$python = '.\backend\.venv\Scripts\python.exe'
& $python -m pip check
node.exe --version
npm.cmd --version
```

Сохрани базовый хеш и перечень чужих правок. При ошибке любой команды останови этап и выясни причину. Сверяй зависимости с `backend/requirements.txt` и `frontend/package-lock.json`. Нужны готовые `.venv`, `frontend/node_modules` и Microsoft Edge для синтетических тестов Playwright. Django читает `DJANGO_SECRET_KEY` или локальный `backend/.django-secret-key`. Не выводи секреты и значения из `.env.local`.

## Автотесты без серверов

```powershell
& $python -X utf8 backend/manage.py check
& $python -X utf8 backend/manage.py makemigrations --check --dry-run
& $python -X utf8 backend/manage.py test interface data

Push-Location .\frontend
try {
    .\node_modules\.bin\tsc.cmd --noEmit
    .\node_modules\.bin\eslint.cmd src --ext .tsx,.ts --max-warnings 0
    npm.cmd test -- --watchAll=false --runInBand
} finally {
    Pop-Location
}
```

Проверяй код выхода каждой команды отдельно. Ожидаются ноль ошибок, отсутствие новых миграций и успешные тесты обеих частей. Django создаёт тестовую БД. Не запускай обычный `manage.py migrate` на рабочей базе. В `frontend/src/journal.test.tsx` используется синтетический журнал с подменой Axios. Внешние интеграции проверяй только с перехватом сети. Для повторной проверки сбоя укажи имя теста после `manage.py test`, затем повтори весь затронутый набор.

## Сборка

После любых правок сохрани текущий `frontend/build` вне репозитория и выполни блок рабочей сборки из корневого AGENTS.md. Проверь каждую точку входа манифеста на диске и в `index.html`. Если nginx запущен, сравни ссылки на JS и CSS на `http://127.0.0.1/` с манифестом. Перезапуск для смены статики не нужен. При неустранимой ошибке верни предыдущую сборку целиком. Не меняй БД, вложения и конфигурацию прокси.

## Локальный запуск с пустым журналом

React обращается к относительным URL `/interface/...`. У `npm.cmd start` нет настроенного прокси. Для совместной проверки раздавай сборку и API с одного адреса. Блок ниже запускает однопоточный сервер на свободном порту loopback. Он подменяет пути БД и вложений до инициализации Django. При занятом порте рабочего журнала останавливать процессы не нужно.

```powershell
@'
import os, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from wsgiref.simple_server import make_server

sys.path.insert(0, str(Path("backend").resolve()))
os.environ["DJANGO_SETTINGS_MODULE"] = "web.settings"
from web import settings
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.urls import path
from django.views.static import serve

build = Path("frontend/build").resolve()
if not (build / "index.html").is_file():
    raise SystemExit("Missing frontend/build/index.html")
with TemporaryDirectory() as tmp:
    settings.DATABASES["default"]["NAME"] = Path(tmp) / "test.sqlite3"
    settings.MEDIA_ROOT = Path(tmp) / "media"
    app = get_wsgi_application()
    call_command("migrate", interactive=False, verbosity=0)
    from web.urls import urlpatterns
    urlpatterns.extend([
        path("", serve, {"document_root": build, "path": "index.html"}),
        path("static/<path:path>", serve, {"document_root": build / "static"}),
    ])
    with make_server("127.0.0.1", 0, app) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
'@ | & $python -X utf8 -
```

Открой напечатанный URL. Проверь HTTP 200 для страницы, JS, CSS и GET `/interface/get_journal` без конечного слеша. В JSON ожидаются `ok: true` и объект `result` с пустыми коллекциями. Проверь отсутствие ошибок загрузки. Останови сервер через Ctrl+C. Временный каталог удаляется при штатном выходе.

Этот запуск проверяет пустое состояние. Для проверки прокрутки по обеим осям и совпадения строк имён и оценок нужен заполненный синтетический журнал в узком и широком окне. Проверку прокси с `X-Real-IP` и повторного запуска штатного приложения передай менеджеру отдельно. Не подключай рабочие данные и не отправляй запросы записи для диагностики.

## Передача на проверку

Выполни `git diff --check` и `git status --short`. Проверь каждый файл по отдельности. Передай менеджеру ветку `devops`, базовый и проверенный хеши, список файлов, результаты команд, пропущенные сценарии, дефекты и путь к резервной копии. Не включай данные журнала, локальные настройки и артефакты сборки в коммит. Не публикуй ветку без поручения.
