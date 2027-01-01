"""Store grading materials as separate attachments of the selected graph."""
from pathlib import Path

from data.models import File
from data.services import records


def attach(graph, content, created):
    item = File.objects.create(file=content)
    created.append(item)
    graph.files_pk.add(item)
    return records([item])[0]


def update_keys(graph, state, request, created):
    keys = state.setdefault('criteria', [])
    target = request.POST.get('replace')
    incoming = request.FILES.getlist('keyfile')
    if not incoming or sum(f.size for f in incoming) > 15 * 1024**2 or len(keys) + len(incoming) - bool(target) > 24:
        raise ValueError('До 24 файлов, не более 15 МБ за одну загрузку.')
    if target and (len(incoming) != 1 or not any(str(k['pk']) == target for k in keys)):
        raise ValueError('Выберите один файл для замены.')
    for f in incoming:
        if not f.size or Path(f.name).suffix.lower() not in ('.txt', '.png', '.jpg', '.jpeg', '.docx', '.pdf', '.xlsx', '.webp', '.odt', '.ods', '.doc', '.xls'):
            raise ValueError('Нужен непустой текст, изображение, PDF или офисный документ.')
        item = attach(graph, f, created)
        if target:
            keys[keys.index(next(k for k in keys if str(k['pk']) == target))] = item
        else:
            keys.append(item)
    state.pop('combined', None)
    state.pop('warnings', None)
    state['finished'] = False


def finalize(graph, lesson, state):
    keys = state.get('criteria', [])
    if not keys or not state.get('photos'):
        raise ValueError('Сначала сохраните сканы и файлы ключей.')
    expected = [item for item in state['files'] if item['fields']['file'].lower().endswith('.zip')] + keys
    files = graph.files_pk.in_bulk([f['pk'] for f in expected])
    if len(expected) != len(keys) + 1 or any(
        item['pk'] not in files or files[item['pk']].file.name != item['fields']['file']
        or not files[item['pk']].file.storage.exists(item['fields']['file']) for item in expected
    ):
        raise ValueError('Вложение графы недоступно. Проверьте список файлов.')
    step = 'Выставляем оценки'
    if not any(p['title'] == step for p in lesson.puncts):
        lesson.puncts.append(dict(title=step, checked=True))
    for punct in lesson.puncts:
        if punct['title'] == step:
            punct['checked'] = True
    lesson.save(update_fields=['puncts'])
    state['finished'] = True
