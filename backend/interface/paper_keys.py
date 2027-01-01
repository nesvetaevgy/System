"""Graph-scoped key files and a local, photo-first handoff document."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from django.core.files.base import ContentFile
from docx import Document
from docx.shared import Mm
from PIL import Image, ImageOps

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


def append_key(document, data, extension):
    if extension == '.txt':
        document.add_paragraph(data.decode('utf-8-sig'))
    elif extension in ('.png', '.jpg', '.jpeg', '.webp'):
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height > 24000000 or getattr(source, 'n_frames', 1) > 1:
                raise ValueError()
            photo = ImageOps.exif_transpose(source)
            buf = BytesIO()
            photo.save(buf, 'PNG')
            scale = min(Mm(180) / photo.width, Mm(240) / photo.height)
            document.add_picture(buf, int(photo.width * scale), int(photo.height * scale))
    elif extension == '.docx':
        with ZipFile(BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 32 * 1024**2:
                raise ValueError()
        source = Document(BytesIO(data))
        if source.tables or not any(p.text for p in source.paragraphs) or source.element.body.xpath(
                './/w:drawing|.//w:object|.//w:pict|.//m:oMath|.//w:hyperlink|.//w:vertAlign'):
            raise ValueError()
        for paragraph in source.paragraphs:
            document.add_paragraph(paragraph.text)
        return 'Включён текст DOCX без оформления. Сверьте с оригиналом.'
    else:
        raise ValueError()


def finalize(graph, lesson, state, created):
    keys = state.get('criteria', [])
    if not keys or not state.get('photos'):
        raise ValueError('Сначала сохраните сканы и файлы ключей.')
    if not state.get('combined'):
        files = graph.files_pk.in_bulk([f['pk'] for f in state['files'] + keys])
        if len(files) != len(state['files']) + len(keys):
            raise ValueError('Вложение графы недоступно. Проверьте список файлов.')
        with files[state['files'][1]['pk']].file.open('rb') as stream:
            document = Document(stream)
        warnings = []
        for index, key in enumerate(keys, 1):
            item = files[key['pk']]
            heading = document.add_heading(f'Ключи и критерии · {index}', level=1)
            heading.paragraph_format.page_break_before = True
            with item.file.open('rb') as stream:
                data = stream.read()
            try:
                warning = append_key(document, data, Path(item.file.name).suffix.lower())
            except Exception:
                warning = 'Не включён в DOCX. Приложите оригинал отдельно.'
                document.add_paragraph(warning)
            if warning:
                warnings.append(f'{index}. {item.file.name} — {warning}')
        buf = BytesIO()
        document.save(buf)
        state['combined'] = attach(graph, ContentFile(buf.getvalue(), name=f'Проверка-{lesson.pk}-{graph.pk}.docx'), created)
        state['warnings'] = warnings
    step = 'Выставляем оценки'
    if not any(p['title'] == step for p in lesson.puncts):
        lesson.puncts.append(dict(title=step, checked=True))
    for punct in lesson.puncts:
        if punct['title'] == step:
            punct['checked'] = True
    lesson.save(update_fields=['puncts'])
    state['finished'] = True
