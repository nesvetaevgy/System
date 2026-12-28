# Фронтенд электронного журнала

Работай из корня проекта в PowerShell. Прочитай [общие правила](../AGENTS.md) и [требования безопасности](../SECURITY.md). Проверь `git status --short`, `git branch --show-current` и `git worktree list`. Сохраняй чужие правки.

Локально и в `origin` оставляй только две постоянные ветки — `dev` и `main`. Порядок выпуска — `dev` → `main`. Для изолированной проверки используй отдельную копию с detached HEAD от согласованной ревизии `dev`. Передай коммит для включения в `dev`. Не создавай ветки по ролям и не публикуй изменения самостоятельно.

Ограничь правки каталогом `frontend/`. Запуск проекта через `run.py` и конфигурация `proxy/` относятся к общей проверке. Не редактируй вручную зависимости, сборку, архивы и локальные настройки.

Перед правками опиши ожидаемое поведение и найди соответствующий тест. Считай действующие запросы рабочим контрактом. Согласуй расширения заранее. Используй синтетические данные и подменяй сетевые вызовы.

## Где менять клиент

- Страница входа до загрузки React — [шаблон Django](../backend/interface/templates/journal/login.html). В dev тема Windows 98 подключается из `src/windows98.css`. Сверяй вход с навигацией, фоном `#008080` и пиктограммой `src/static/journal98.svg`. На телефоне сохраняй область касания не менее 44 пикселей для основных действий. Не открывай доступ к сборке для оформления формы.
- Загрузка и выбор журнала — `src/App.tsx`, `src/useJournal.tsx`, `src/hooks/useStoredSelection.ts`, `src/journalSelectors.ts`. Общие типы — `src/types.tsx`.
- В `src/components/` ищи навигацию в `navigation/`, таблицу в `table/`, редакторы урока, граф и заданий в `dialog/`. Импорт разделён между `dnevnik/` и `yandex/`.
- Правила оценок, среднего и посещаемости — `src/scores.ts`, `src/averages.ts`, `src/participation.ts`. Предупреждения о контрольных — `src/controlWork.ts`. Статические ресурсы — `public/` и `src/static/`.

## Запросы к бэкенду

Путь — `/interface/<метод>` без завершающего слеша. В `src/utils.tsx` функции `fetchGet<T>` и `fetchPost<T>` возвращают `result` из ответа `{ok: true, result: T}`. Для POST передавай объект JSON, для загрузки файлов — FormData. В таблицах указаны имена полей тела запроса. Идентификаторы `Pk` числовые.

`fetchPost` ставит запросы с одним `lesson_pk` в очередь, включая FormData. Передавай этот ключ для последовательных изменений урока. Сохраняй вызов `finishEdits()` перед открытием импорта CSV и подтверждением изменений Дневник.ру. В `src/index.tsx` для Axios настроены cookie `csrftoken` и заголовок `X-CSRFToken`.

### Загрузка

`JournalProvider` получает снимок одним `GET /interface/get_journal` без параметров. Тип `JournalSnapshot` описан в `src/useJournal.tsx`. Массивы `allSubjects`, `allClasses`, `allStudents`, `allLessons` содержат объекты `{pk, fields}`. Словари `allGraphs` и `allFiles` содержат поля по ключу pk. В `allGraphs[graphPk].scores[studentPk]` лежит `{score, note}`. Отсутствие записи означает пустую ячейку.

### POST для уроков, граф и оценок

| Метод | Поля | Как использовать результат |
| --- | --- | --- |
| `create_lesson` | `subject_pk, class_pk, quarter`, при копировании ещё `copy_lesson_pk` | Преобразуй ApiLesson через `parseLesson` в `src/lessons.ts`. |
| `delete_lesson` | `pk, lesson_pk` с одинаковым ID | Закрой диалог и убери урок из списка. |
| `update_lesson_<поле>` | `lesson_pk, value` | Для `date` передай YYYY-MM-DD, для `theme`, `theme_fact`, `description`, `homework` — строку, для `puncts` и `tasks` — массив Punct[] или Task[] соответственно. |
| `toggle_lesson_<поле>` | `lesson_pk` | Инвертируй `pick_notebooks`, `change_notebooks`, `first_lesson` или `last_lesson` после успеха. |
| `create_lesson_graph` | `lesson_pk, graph_label` | Добавь Graph с полученными `fields.scores` и `fields.weight`, обнови `graphs_pk`. |
| `delete_lesson_graph` | `lesson_pk, graph_label` | Удали возвращённый ID из `graphs_pk` и `allGraphs`. |
| `update_graph_label` | `lesson_pk, graph_pk, value` | Обнови название графы. |
| `update_score_score` | `lesson_pk, graph_pk, student_pk, value` | Передай весь массив `{graph_pk, score: Score}[]` в `applyScores`. Ответ может затрагивать несколько граф. |
| `upload_lesson_files`, `upload_graph_files` | FormData с `lesson_pk` или `graph_pk` соответственно и файлами `file_0`, `file_1`, … | Внеси File[] в `allFiles` и обнови `files_pk`. |
| `delete_lesson_file`, `delete_graph_file` | `file_pk` | Удали ссылку и запись файла. |
| `change_penalty` | `lesson_pk, action: 'add_batch', rows: {student_pk, note}[]` | Добавь полученные LessonPenalty[]. |
| `change_penalty` | `lesson_pk, student_pk, entry_pk, action, value` | Для `note` передай текст, для `cancel` и `restore` — флаг отмены. При ошибке верни прежнее значение. |

### Импорт и документы

- **Дневник.ру** — `POST /interface/dnevnik` через `diaryRequest` в `dnevnik/diaryApi.ts`. Передай `X-Diary-Session`, `X-CSRFToken` и JSON `{action, changes?}`. Запусти `sync`, опрашивай `status` до `ready` или `error`, заверши сеанс через `close`. Подсвети временные оценки в таблице без изменения средних. Только после подтверждения для `apply` передай изменения текущего класса, предмета, учебного года и периода `{lesson, group, subject, date, graph, label, cells}[]`. Для новой графы `graph` равен null. Для выбранных новых дат добавь `lessons: {lesson, group, subject, date, quarter}[]` с временными отрицательными номерами, ответ составляют `lessons` и `changes`. До подтверждения исключай предлагаемые занятия из редактирования и расчётов. Для новых занятий предлагай одну ОТВ и передавай необязательное theme в lessons. Даты размещай одной колонкой под заголовком. Для изменённых тем показывай прежнее и предложенное значения, передавай выбранные изменения в themes с исходным before. Пропускай неоднозначные темы и значения длиннее 128 символов. Элемент `cells` содержит `student, before, value`. Объедини полученные SavedChange[] с локальным журналом. Никогда не отправляй правки на Дневник.ру.
- **Получение CSV** — `POST /interface/yandex_export` в `yandex/Download.tsx`. Заголовок `X-Export-Session`, тело `{action}` со значением `start`, `status` или `cancel`. Читай Report прямо из `response.data`. При `waiting` продолжай опрос, при `ready` используй `text` и `name`. Учитывай `idle`, `closed` и `error`.
- **Подтверждение CSV** — `fetchPost('import_yandex', …)` в `yandex/Preview.tsx`. Передай `lesson_pk, date, group, subject, graph, label, cells`. Элемент `cells` содержит `student, before, value, replace`. Включай только выбранные изменения без конфликтов. Результат — словарь Cell по ID ученика.
- **Докладная** — `POST /interface/memo_docx` в `dialog/Memo.tsx`. Передай проверенные поля `recipient, school, director, title, date, signature, body` через URLSearchParams. Скачай ответ как Blob с расширением .docx.

## Состояние и проверка

- При загрузке, создании и копировании урока преобразуй календарную дату в Date на полночь UTC. Для записи используй YYYY-MM-DD. Проверь смену учебного года, четверти и полугодия в старших классах.
- Используй функциональные сеттеры. Сохраняй ссылки на неизменённые графы и ячейки для TableColumn и ScoreCell. Обычная оценка сохраняет заметку. При отметке отсутствия учитывай все изменения из ответа.
- Вес относится к графе. Нулевой вес исключает оценку из среднего. При нулевом суммарном весе показывай прочерк. Предложения импорта держи отдельно от `allGraphs` и `defaultValue`. Ручной ввод заменяет предложение.
- При изменении поведения обнови тесты рядом с кодом и передай описание для корневого README. Сценарии интерфейса находятся в `src/journal.test.tsx`. На синтетическом журнале проверь пустой период, сохранение и отмену с клавиатуры, доступные названия, повторную загрузку, узкое и широкое окно, обе оси прокрутки и совпадение строк имён и оценок.
- Не включай реальные персональные данные, заметки, вложения, содержимое страниц входа и данные сеанса в тесты, снимки, отчёты или Git.

### Проверка frontend

Из корня проекта с установленными зависимостями `frontend/node_modules` выполни

```powershell
.\frontend\check.ps1
```

Команда последовательно запускает TypeScript без генерации файлов, ESLint без допуска предупреждений и все клиентские тесты Jest в одном процессе. При ошибке выполнение прекращается. Серверы, рабочая БД и сборка для этой команды не нужны.

Регрессия в `src/touch.test.tsx` проверяет, что касание отключает экранную клавиатуру через `inputMode` и открывает панель. Выбор оценки, пропуска и очистка вызывают сохранение один раз. Отмена сохраняет прежнее значение, мышь возвращает текстовый ввод. Прокручивай таблицу внутри окна, не всю страницу. Для оформления полос в Chromium сохраняй у #table значения scrollbar-width и scrollbar-color auto. Проверку прокрутки, геометрии и поведения на реальном движке оставь для общего браузерного сценария.

Проверь `git diff --check` и `git status --short`. Передай базовую и итоговую ревизии, список файлов, результаты проверок и оставшиеся риски.
