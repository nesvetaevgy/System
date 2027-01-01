from datetime import date
from json import loads

from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from data import services
from data.snapshot import catalog
from data.task_points import update_tasks
from data.yandex_import import apply_grades
from data.models import Graph, Lesson


def response_ok(result=None):
    return JsonResponse({'ok': True, 'result': result})


def read_view(query):
    def view(request):
        return response_ok(query())
    return view


def json_view(action):
    @require_POST
    def view(request):
        try:
            return response_ok(action(loads(request.body)))
        except ValidationError as error:
            return JsonResponse({'ok': False, 'error': error.messages[0]}, status=400)
    return view


def field_view(model, pk_key, field, convert=None):
    def update(params):
        value = params['value']
        instance = model.objects.get(pk=params[pk_key])
        services.save_field(instance, field, convert(value) if convert else value)
    return json_view(update)


def toggle_view(field):
    return json_view(lambda p: services.toggle_lesson(p['lesson_pk'], field))


def upload_view(model, pk_key, relation='files_pk'):
    @require_POST
    def view(request):
        pk = request.POST.get(pk_key, '')
        owner = model.objects.filter(pk=int(pk)).first() if pk.isdecimal() and len(pk) <= 18 else None
        if not owner:
            return JsonResponse({'ok': False, 'error': 'Проверьте получателя файла.'}, status=400)
        return response_ok(services.upload_files(owner, request.FILES, relation))
    return view


@never_cache
@ensure_csrf_cookie
def get_journal(request):
    from .papers import enabled
    data = services.journal()
    if enabled(request):
        data['scanner'] = True
    return JsonResponse(
        {'ok': True, 'result': data},
        json_dumps_params={'ensure_ascii': False, 'separators': (',', ':')},
    )


get_catalog = never_cache(read_view(catalog))
get_all_subjects = read_view(services.get_all_subjects)
get_all_classes = read_view(services.get_all_classes)
get_all_students = read_view(services.get_all_students)
get_all_lessons = read_view(services.get_all_lessons)
get_all_graphs = read_view(services.get_all_graphs)
get_all_scores = read_view(services.get_all_scores)
get_all_files = read_view(services.get_all_files)

def graph_label(value):
    if not isinstance(value, str):
        raise ValidationError('Укажите название графы.')
    return Graph.display_label(Graph._meta.get_field('label').clean(value.strip(), None))


def transfer_reason(value):
    if not isinstance(value, str):
        raise ValidationError('Причина переноса должна быть текстом.')
    return value or None


update_graph_label = field_view(Graph, 'graph_pk', 'label', graph_label)
update_graph_note = field_view(Graph, 'graph_pk', 'note')
upload_graph_files = upload_view(Graph, 'graph_pk')
upload_lesson_files = upload_view(Lesson, 'lesson_pk')
upload_homework_files = upload_view(Lesson, 'lesson_pk', 'homework_files_pk')
delete_lesson_file = json_view(lambda p: services.delete_file(p['file_pk'], 'lesson_set', p.get('lesson_pk')))
delete_graph_file = json_view(lambda p: services.delete_file(p['file_pk'], 'graph_set', p.get('graph_pk')))


@json_view
def delete_homework_file(p):
    if type(p.get('lesson_pk')) is not int or type(p.get('file_pk')) is not int:
        raise ValidationError('Укажите занятие и файл.')
    return services.delete_file(p['file_pk'], 'homework_lessons', p['lesson_pk'])

update_lesson_date = field_view(Lesson, 'lesson_pk', 'date', date.fromisoformat)
update_lesson_theme = field_view(Lesson, 'lesson_pk', 'theme')
update_lesson_transfer_reason = field_view(Lesson, 'lesson_pk', 'transfer_reason', transfer_reason)
update_lesson_theme_fact = field_view(Lesson, 'lesson_pk', 'theme_fact')
update_lesson_description = field_view(Lesson, 'lesson_pk', 'description')
update_lesson_tasks = json_view(lambda p: update_tasks(p['lesson_pk'], p['value']))
update_lesson_homework = field_view(Lesson, 'lesson_pk', 'homework')
update_lesson_puncts = field_view(Lesson, 'lesson_pk', 'puncts')
toggle_lesson_pick_notebooks = toggle_view('pick_notebooks')
toggle_lesson_change_notebooks = toggle_view('change_notebooks')
toggle_lesson_first_lesson = toggle_view('first_lesson')
toggle_lesson_last_lesson = toggle_view('last_lesson')


def protected_action(action):
    @require_POST
    def view(request):
        try:
            return response_ok(action(loads(request.body)))
        except (ValueError, ValidationError):
            return JsonResponse({'ok': False, 'error': 'Проверьте данные запроса.'}, status=400)
    return view


import_yandex = protected_action(apply_grades)
lesson_event = protected_action(services.lesson_event)


@protected_action
def change_penalty(params):
    if not isinstance(params, dict):
        raise ValidationError('Неверный запрос.')
    if params.get('action') == 'add_batch':
        if type(params.get('lesson_pk')) is not int or not 0 < params['lesson_pk'] < 2**63:
            raise ValidationError('Неверное занятие.')
        return services.add_penalties(params['lesson_pk'], params.get('rows'))
    for key in ('lesson_pk', 'student_pk', 'entry_pk'):
        if key == 'entry_pk' and key not in params:
            continue
        if type(params.get(key)) is not int or not 0 < params[key] < 2**63:
            raise ValidationError('Неверный идентификатор.')
    return services.change_penalty(params['lesson_pk'], params['student_pk'], params.get('action'),
                                   params.get('entry_pk'), params.get('value'))


@json_view
def update_score_score(params):
    return services.update_score_score(
        params['lesson_pk'], params['graph_pk'], params['student_pk'], params['value']
    )


@json_view
def update_score_note(params):
    return services.update_score_note(params['graph_pk'], params['student_pk'], params['value'])


@json_view
def create_lesson(params):
    return services.create_lesson(
        params['subject_pk'], params['class_pk'], params['quarter'], params.get('copy_lesson_pk')
    )


@json_view
def create_lesson_graph(params):
    return services.create_lesson_graph(params['lesson_pk'], graph_label(params['graph_label']))


@json_view
def delete_lesson_graph(params):
    return services.delete_lesson_graph(params['lesson_pk'], params['graph_label'])


@json_view
def delete_lesson(params):
    Lesson.objects.get(pk=params['pk']).delete()
