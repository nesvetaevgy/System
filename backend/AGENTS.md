# Бэкенд журнала · ветка `backend`

Работай только с файлами `backend/` и передавай изменения на проверку только из ветки `backend`. Прочитай корневой AGENTS.md. Из корня проекта в PowerShell выполни `git status --short --branch` и `git rev-parse HEAD`. Если рабочий каталог занят, не переключай чужую ветку. Используй отдельную рабочую копию `backend`.

Действующие запросы фронтенда считай эталоном. При расхождении воспроизведи запрос в тесте Django и исправляй сервер. Сохраняй имена полей, HTTP-методы, форматы ответов и ошибки. Перед изменением контракта зафиксируй их в тестах и согласуй изменение. Фронтенд используй только для чтения.

## Где работать

- `web/urls.py` подключает маршруты, `web/settings.py` задаёт настройки Django. Не переноси локальные секреты в Git.
- В `interface/urls.py` и `interface/views.py` проверяй маршруты, параметры и права. Отдельные обработчики находятся в `interface/dnevnik.py`, `yandex.py` и `memo.py`.
- В `data/models.py` описывай схему, в `data/snapshot.py` собирай снимок, в `data/services.py` выполняй операции записи. Импорт проверяй в `data/diary_import.py` и `data/yandex_import.py`.
- Проверяй принадлежность ученика классу и предмету, связь графы с уроком и допустимость поля. Для пакетных записей проверяй дубли, исходные значения и откат всей транзакции при конфликте. Измеряй число SQL-запросов на синтетических наборах.

## Контракт фронтенда

Путь каждого метода — `/interface/<метод>` без конечного слеша. Сверяй вызовы в `frontend/src/utils.tsx`, `useJournal.tsx`, `lessons.ts` и `components/{dialog,table,dnevnik,yandex}/`. Ниже указаны поля тела и значение `result` успешного ответа `{"ok":true,"result":...}`. По умолчанию запись идёт через POST с JSON. Идентификаторы числовые, даты имеют формат `YYYY-MM-DD`, оценки передаются строками.

`fetchPost` последовательно отправляет запросы с одним `lesson_pk`. Сохраняй это поле в контракте, даже если обработчик использует другой ключ. Для `change_penalty`, `import_yandex`, `yandex_export` и `memo_docx` клиент передаёт `X-CSRFToken` из cookie `csrftoken`.

### Загрузка

`GET get_journal` без параметров выдаёт cookie CSRF и единый снимок без кеширования.

- `allSubjects`, `allClasses`, `allStudents`, `allLessons` — массивы `{pk, fields}`. Урок содержит числовые `class_pk`, `subject_pk`, массивы `graphs_pk`, `files_pk` и `penalties`.
- `allFiles[filePk]` содержит `{file}`. В `allGraphs[graphPk]` находятся `{label, weight, note, files_pk, scores}`. В `scores[studentPk]` лежит ячейка `{score, note}`. Отсутствие ключа означает пустую ячейку.
- Вес графы берётся из `WorkWeight` по метке, по умолчанию 1. У ячейки веса нет. Для `finalGrades["год:класс:предмет:период"][studentPk]` учитывай оценки 1–5 с положительным весом. Год начинается 1 сентября, периоды 10–11 классов — `s1`, `s2`, остальных — `q1`–`q4`. Округляй исходное среднее вверх от дробной части 0,6.

### Уроки, графы и файлы

| POST | Поля запроса | Результат |
| --- | --- | --- |
| `create_lesson` | `subject_pk, class_pk, quarter`, при копировании ещё `copy_lesson_pk` | Запись урока `{model, pk, fields}` с датой |
| `update_lesson_<поле>` | `lesson_pk, value` | `null` |
| `toggle_lesson_<поле>` | `lesson_pk` | `null`, флаг инвертирован |
| `delete_lesson` | `pk, lesson_pk` с одинаковым ID | `null` |
| `create_lesson_graph` | `lesson_pk, graph_label` | Запись графы с `fields.weight` и `fields.scores` |
| `delete_lesson_graph` | `lesson_pk, graph_label` | ID удалённой графы |
| `update_graph_label` | `lesson_pk, graph_pk, value` | `null` |
| `upload_lesson_files`, `upload_graph_files` | FormData с `lesson_pk` или `graph_pk` соответственно и файлами `file_0` … `file_31` | Массив записей файлов |
| `delete_lesson_file`, `delete_graph_file` | `file_pk` | `null` |

Для обновления разрешены `date`, `theme`, `theme_fact`, `description`, `homework`, `tasks` (массив заданий) и `puncts` (массив `{title, checked}`). Для переключения разрешены `pick_notebooks`, `change_notebooks`, `first_lesson`, `last_lesson`. Задавай соответствия явно на сервере.

### Оценки и начисления

Пример `POST /interface/update_score_score` на вымышленных ID и полный ответ сервера

```json
{"lesson_pk":11,"graph_pk":22,"student_pk":33,"value":"5"}
```

```json
{"ok":true,"result":[{"graph_pk":22,"score":{"model":"data.score","pk":44,"fields":{"student_pk":33,"score":"5","note":""}}}]}
```

Возвращай массив всех затронутых граф. Обычная оценка меняет одну ячейку с сохранением заметки. `Н`, `П`, `Б`, `Д`, `О` и `-` распространяются на занятие. Новые графы наследуют только `Н`, `П`, `Д` и `-` без заметок. В обоих случаях исключай `Н` и `Д` для `Д/Р`.

`POST change_penalty` возвращает начисление `{pk, student_id, note, cancelled}` либо массив начислений для пакета.

- Для `action: "add_batch"` передаются `lesson_pk` и `rows` из 1–500 объектов `{student_pk, note}`. Длина примечания до 2000 символов.
- Для `note`, `cancel`, `restore` передаются `action, lesson_pk, student_pk, entry_pk, value`. Значение — текст либо флаг отмены. Сервер также поддерживает `add` с `lesson_pk, student_pk`.

### Импорт и документы

Для браузерных интеграций используй локальный nginx с `X-Real-IP`, разрешённый Origin и один процесс Django. Сохраняй UUID сеанса между запросами. Вход выполняет пользователь. Не читай и не сохраняй данные входа. Изменения записывай только в локальный журнал.

- `POST dnevnik` принимает `X-Diary-Session` и `{action}`. Для `sync` и `status` возвращается состояние `busy`, `ready` или `error` в поле `status`, сообщение и по готовности `tables, warnings`. Для `close` результат — `{}`. Обрабатывай события Playwright между запросами.
- Для `action: "apply"` добавляется массив `changes` из `{lesson, group, subject, date, graph, label, cells}`. Значение `graph: null` означает создание графы. Элемент `cells` содержит `{student, before, value}`. Верни массив `{lesson, graph, label, scores}` с изменёнными ячейками и дополнительным `weight` для новой графы.
- `POST yandex_export` принимает `X-Export-Session` и `{action}` со значением `start`, `status` или `cancel`. Ответ без обёртки — `{status, message?}` для `waiting`, `idle`, `closed`, `error` либо `{status:"ready", name, text}` с CSV.
- `POST import_yandex` принимает `{lesson_pk, date, group, subject, graph, label, cells}`. Для `Д/Р` или `П/Р` передаются 1–2000 ячеек `{student, before, value, replace}` с оценками «2»–«5». Для замены непустой оценки требуется `replace: true`. Верни словарь изменённых ячеек по ID ученика.
- `POST memo_docx` принимает форму `application/x-www-form-urlencoded` с полями `recipient, school, director, title, body, date, signature`. Возвращай бинарный DOCX без JSON и без сохранения документа.

### Ошибки и совместимость

- В `json_view` ошибка Django `ValidationError` даёт HTTP 400 и `{ok:false, error}`. Не предполагается, что этот обработчик перехватывает все исключения. Для `change_penalty` и `import_yandex` ошибки валидации и разбора JSON дают 400 с общей ошибкой. При отказе CSRF возможен 403.
- Для `dnevnik` и `yandex_export` ошибки параметров дают 400, ограничения локального доступа — 403 с `{error}`. Конфликт данных или сеанса Дневник.ру даёт 409. Невалидная форма `memo_docx` даёт 400 без JSON.
- Сохраняй отдельные GET-методы `get_all_subjects`, `get_all_classes`, `get_all_students`, `get_all_lessons` (массивы записей), `get_all_graphs`, `get_all_scores`, `get_all_files` (словари по ID) и `memo_profile` (`{surname, school}`). Для POST `update_graph_note` нужны `graph_pk, value`, результат `null`. Для `update_score_note` нужны `graph_pk, student_pk, value`, результат — запись оценки.

## Проверка и передача

Проверяй изменения в `data/tests.py`, `interface/tests.py`, `interface/test_dnevnik.py` и `interface/test_yandex.py`. Используй тестовую БД и синтетические страницы с перехватом сети. Для рабочей миграции нужны согласование, резервная копия и план восстановления. Не исследуй данные через записывающие запросы. Не включай персональные данные в примеры, вывод или Git.

```powershell
$python = '.\backend\.venv\Scripts\python.exe'
& $python -X utf8 backend/manage.py check
& $python -X utf8 backend/manage.py makemigrations --check --dry-run
& $python -X utf8 backend/manage.py test interface data
& $python -X utf8 -m unittest test_launch_journal
git diff --check
git status --short --branch
```

Проверь состав коммита пофайлово. Передай менеджеру базовую ревизию, хеш ветки `backend`, список файлов, результаты команд и открытые вопросы. Приложи фронтенду пример контракта, тестировщику граничные случаи, DevOps сведения о миграциях. Передай обновление `frontend/build` менеджеру по корневой инструкции. Не публикуй ветку без поручения.
