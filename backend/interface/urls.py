from django.urls import path

from . import views
from .papers import papers
from .backup import backup
from .catalog import catalog_access, change_catalog
from .dnevnik import dnevnik
from .memo import memo_docx, memo_profile
from .materials import materials
from .ktp import ktp
from . import programs
from .analysis import analysis, graph_analysis
from .performance import performance
from .yandex import yandex_export

urlpatterns = [
    path('papers', papers),
    path('backup', backup),
    path('catalog_access', catalog_access),
    path('export_access', catalog_access, {'export_only': True}),
    path('change_catalog', change_catalog),
    path('dnevnik', dnevnik),
    path('get_journal', views.get_journal),
    path('get_catalog', views.get_catalog),
    path('lesson_event', views.lesson_event),
    path('change_penalty', views.change_penalty),
    path('import_yandex', views.import_yandex),
    path('yandex_export', yandex_export),
    path('memo_docx', memo_docx),
    path('materials', materials),
    path('ktp', ktp),
    path('performance', performance),
    path('analysis', analysis),
    path('graph_analysis', graph_analysis),
    path('programs', performance, dict(build=programs.report, export=programs.xlsx,
                                      mime=programs.MIME, filename='programs.xlsx')),
    path('memo_profile', memo_profile),
    path('get_all_subjects', views.get_all_subjects),
    path('get_all_classes', views.get_all_classes),
    path('get_all_students', views.get_all_students),
    path('get_all_lessons', views.get_all_lessons),
    path('get_all_graphs', views.get_all_graphs),
    path('get_all_scores', views.get_all_scores),
    path('get_all_files', views.get_all_files),
    path('update_graph_label', views.update_graph_label),
    path('update_graph_note', views.update_graph_note),
    path('upload_graph_files', views.upload_graph_files),
    path('delete_graph_file', views.delete_graph_file),
    path('update_score_score', views.update_score_score),
    path('update_score_note', views.update_score_note),
    path('create_lesson', views.create_lesson),
    path('update_lesson_date', views.update_lesson_date),
    path('update_lesson_theme', views.update_lesson_theme),
    path('update_lesson_transfer_reason', views.update_lesson_transfer_reason),
    path('update_lesson_theme_fact', views.update_lesson_theme_fact),
    path('create_lesson_graph', views.create_lesson_graph),
    path('delete_lesson_graph', views.delete_lesson_graph),
    path('update_lesson_description', views.update_lesson_description),
    path('upload_lesson_files', views.upload_lesson_files),
    path('upload_homework_files', views.upload_homework_files),
    path('delete_homework_file', views.delete_homework_file),
    path('delete_lesson_file', views.delete_lesson_file),
    path('update_lesson_tasks', views.update_lesson_tasks),
    path('update_lesson_homework', views.update_lesson_homework),
    path('toggle_lesson_pick_notebooks', views.toggle_lesson_pick_notebooks),
    path('toggle_lesson_change_notebooks', views.toggle_lesson_change_notebooks),
    path('toggle_lesson_first_lesson', views.toggle_lesson_first_lesson),
    path('toggle_lesson_last_lesson', views.toggle_lesson_last_lesson),
    path('update_lesson_puncts', views.update_lesson_puncts),
    path('delete_lesson', views.delete_lesson),
]
