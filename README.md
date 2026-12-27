# Журнал

## Открыть журнал

Дважды щёлкните ярлык **Журнал** на рабочем столе и введите пароль. С компьютера доступен [локальный журнал](http://127.0.0.1/). Повторный запуск использует работающие службы. В PowerShell из корня проекта тот же запуск выполняет команда:

```powershell
$python = '.\backend\.venv\Scripts\python.exe'
& $python run.py
```

Выберите предмет, класс, учебный год и период. На телефоне прокручивайте таблицу в обе стороны. Коснитесь ячейки, чтобы выбрать оценку, пропуск или «Очистить». На компьютере подтвердите ввод клавишей Enter, отмените через Escape. Нажмите дату для редактирования занятия, плюс для добавления, название графы для её настройки. Столбец «Средний» учитывает веса работ.

Нажмите **Выйти** после работы. Доступ по общему паролю разрешает редактирование журнала. [Администрирование](http://127.0.0.1:8000/admin/) использует отдельную учётную запись Django. Админка и запуск импорта через браузер доступны только на компьютере журнала.

## Открыть с телефона

Установите [ngrok для Windows](https://ngrok.com/download/windows) через Microsoft Store. Один раз подключите аккаунт по [инструкции ngrok](https://dashboard.ngrok.com/get-started/setup/windows). Храните токен в пользовательской конфигурации ngrok вне проекта. Проверьте её командой `ngrok config check`.

```powershell
.\backend\.venv\Scripts\python.exe run.py ngrok
```

Откройте на телефоне HTTPS-ссылку из строки Forwarding и добавьте в закладки. Если ngrok показывает предупреждение, проверьте адрес перед переходом. [Назначенный домен](https://ngrok.com/docs/pricing-limits/free-plan-limits) сохраняется при перезапуске. Для явного выбора добавьте `--domain` и назначенное имя без https://.

Компьютер должен оставаться включённым и подключённым к сети. Туннель публикует только защищённый шлюз 8088. Не направляйте его на 80 или 8000. Трафик проходит через ngrok. Убедитесь, что такой доступ разрешён для ваших данных.

## Остановка и смена пароля

Чтобы отключить только внешний доступ, нажмите Ctrl+C в окне ngrok или выполните `.\backend\.venv\Scripts\python.exe run.py stop-tunnel`. Закрытие вкладки оставляет службы запущенными. После сохранения изменений команда `.\backend\.venv\Scripts\python.exe run.py stop` остановит туннель и локальные службы. Режим `run.py start` запускает локальные службы без открытия вкладки.

Для смены пароля выполните `.\backend\.venv\Scripts\python.exe backend/manage.py set_journal_password`. Введите пароль дважды. Хеш хранится в `backend/.journal-password`. Смена пароля завершает прежние сеансы.

## Первая установка на Windows

Нужны Python 3.14, Node.js с npm, Chrome для проверок и [nginx для Windows](https://nginx.org/en/download.html). Распакуйте поставку nginx в `proxy/`, сохранив проектный `proxy/conf/nginx.conf`. Проверьте наличие `proxy/nginx.exe`, папок logs и temp. Настройки Django находятся в `backend/web/settings.py`.

Только для новой копии с пустой базой выполните из корня проекта:

```powershell
python -m venv backend/.venv
$python = '.\backend\.venv\Scripts\python.exe'
& $python -m pip install -r backend/requirements.txt
& $python -c "import secrets; open('backend/.django-secret-key','x').write(secrets.token_urlsafe(64))"
& $python backend/manage.py migrate
& $python backend/manage.py set_journal_password
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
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
```

Правила проверки и выпуска описаны в [AGENTS.md](AGENTS.md) и [SECURITY.md](SECURITY.md).
