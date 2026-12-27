# Журнал

## Открыть журнал

Запустите Docker Desktop в режиме Linux-контейнеров. Для локальной работы выберите ветку `dev`. Дважды щёлкните ярлык **Журнал** на рабочем столе и введите пароль. С компьютера доступен [локальный журнал](http://127.0.0.1/). При запуске Docker собирает проект из файлов, добавленных в Git. Первая сборка может занять несколько минут. В PowerShell из корня проекта тот же запуск выполняет команда:

```powershell
$python = '.\backend\.venv\Scripts\python.exe'
& $python run.py
```

Выберите предмет, класс, учебный год и период. На телефоне прокручивайте таблицу в обе стороны. Коснитесь ячейки, чтобы выбрать оценку, пропуск или «Очистить». На компьютере подтвердите ввод клавишей Enter, отмените через Escape. Нажмите дату для редактирования занятия, плюс для добавления, название графы для её настройки. Столбец «Средний» учитывает веса работ.

Нажмите **Выйти** после работы. Доступ по общему паролю разрешает редактирование журнала. [Администрирование](http://127.0.0.1:8000/admin/) использует отдельную учётную запись Django. Админка доступна только на компьютере журнала. Для импорта из Яндекс Учебника скачайте CSV и выберите файл через кнопку CSV. Автоматическое получение CSV в Docker недоступно.

**Дневник.ру** работает на компьютере журнала в локальном режиме. Выберите класс, предмет и период, нажмите **Дневник.ру**. В отдельном окне Chrome или Edge войдите сами и откройте нужный журнал. Оставьте окно открытым до загрузки. Синяя подсветка показывает предложенные оценки. До подтверждения они не влияют на средний балл. **Подтвердить** сохраняет предложения текущей таблицы только в местном журнале. **Не подтверждать** убирает их. Ручные правки сохраняются отдельно. По окончании работы закройте отдельное окно.

## Открыть с телефона

Для первоначальной настройки установите [ngrok для Windows](https://ngrok.com/download/windows) через Microsoft Store. Один раз подключите аккаунт по [инструкции ngrok](https://dashboard.ngrok.com/get-started/setup/windows). Храните токен в пользовательской конфигурации ngrok вне проекта. Проверьте её командой `ngrok config check`. Для туннеля нужна чистая ветка `main`. Агент работает в отдельном контейнере и читает `%LOCALAPPDATA%\ngrok\ngrok.yml`. В обоих режимах используется одна рабочая база.

```powershell
.\backend\.venv\Scripts\python.exe run.py stop
git switch main
.\backend\.venv\Scripts\python.exe run.py ngrok
```

Откройте на телефоне HTTPS-ссылку из строки Forwarding и добавьте в закладки. Если ngrok показывает предупреждение, проверьте адрес перед переходом. [Назначенный домен](https://ngrok.com/docs/pricing-limits/free-plan-limits) сохраняется при перезапуске. Для явного выбора добавьте `--domain` и назначенное имя без https://.

Компьютер должен оставаться включённым и подключённым к сети. Туннель публикует только защищённый шлюз 8088. Не направляйте его на 80 или 8000. Трафик проходит через ngrok. Убедитесь, что такой доступ разрешён для ваших данных.

## Остановка и смена пароля

Чтобы отключить только внешний доступ, нажмите Ctrl+C в окне ngrok или выполните `.\backend\.venv\Scripts\python.exe run.py stop-tunnel`. Закрытие вкладки оставляет службы запущенными. После сохранения изменений команда `.\backend\.venv\Scripts\python.exe run.py stop` остановит туннель и локальные службы. Чтобы вернуться к разработке, остановите проект и выполните `git switch dev`. Режим `run.py start` запускает локальные службы без открытия вкладки.

Для смены пароля выполните `.\backend\.venv\Scripts\python.exe backend/manage.py set_journal_password`. Введите пароль дважды. Хеш хранится в `backend/.journal-password`. Смена пароля завершает прежние сеансы.

## Первая установка на Windows

Нужны Git, Docker Desktop с Linux-контейнерами и Python 3.14. Node.js и Chrome на компьютере нужны для профильных тестов. Зависимости приложения, nginx и сборка React устанавливаются внутри образа. Настройки находятся в `backend/web/settings.py` и `proxy/conf/nginx.conf`.

Только для новой копии с пустой базой выполните из корня проекта:

```powershell
python -m venv backend/.venv
$python = '.\backend\.venv\Scripts\python.exe'
& $python -m pip install -r backend/requirements.txt
& $python -c "import secrets; open('backend/.django-secret-key','x').write(secrets.token_urlsafe(64))"
& $python backend/manage.py migrate
& $python backend/manage.py set_journal_password
npm.cmd --prefix frontend ci
git switch dev
& $python run.py shortcut
& $python run.py
```

Для первичного заполнения справочников создайте администратора через `backend/manage.py createsuperuser`. При переносе сохраните вместе базу `backend/db.sqlite3` и вложения `backend/mediafiles/`. Не перезаписывайте их. Обновите ярлык командой `run.py shortcut` через Python проекта.

## Проверки

```powershell
.\backend\check.ps1
.\frontend\check.ps1
.\devops\check.ps1
.\backend\.venv\Scripts\python.exe -X utf8 devops/check_table.py
.\backend\.venv\Scripts\python.exe -X utf8 devops/check_reader.py
```

Правила проверки и выпуска описаны в [AGENTS.md](AGENTS.md) и [SECURITY.md](SECURITY.md).
