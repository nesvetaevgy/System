from datetime import date
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from data.models import Class, Lesson, Score, Student, Subject

from .test_support import SignedInJournal


class JournalApiTests(SignedInJournal, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.group = Class.objects.create(title='7А')
        cls.subject = Subject.objects.create(title='Предмет')
        cls.student = Student.objects.create(class_pk=cls.group, contacts=[])
        cls.lesson = Lesson.objects.create(
            subject_pk=cls.subject, class_pk=cls.group, quarter=1,
            date=date(2026, 9, 1), theme='Тема', tasks=[{'text': 'Задача'}],
        )
        cls.graph = cls.lesson.graphs_pk.create(label='Р/У')
        cls.homework = cls.lesson.graphs_pk.create(label='Д/Р')

    def post(self, method, **params):
        response = self.client.post('/interface/' + method, params, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['ok'])
        return response.json()['result']

    def test_penalty_history_is_scoped_and_survives_reload(self):
        self.student.subjects_pk.add(self.subject)
        params = dict(lesson_pk=self.lesson.pk, student_pk=self.student.pk)
        def change(action, **kwargs):
            return self.post('change_penalty', action=action, **params, **kwargs)

        ids = [change('add')['pk'] for _ in range(3)]
        for i, pk in enumerate(ids):
            change('note', entry_pk=pk, value=f'Note {i}')
        self.assertFalse(change('note', entry_pk=ids[1], value='Edited')['in_memo'])
        for pk in ids[:2]:
            self.assertTrue(change('memo', entry_pk=pk, value=True)['in_memo'])
        self.assertEqual(self.client.post('/interface/change_penalty',
            dict(params, action='memo', entry_pk=ids[0], value='false'), content_type='application/json').status_code, 400)
        change('cancel', entry_pk=ids[1])
        copy = self.post('create_lesson', subject_pk=self.subject.pk, class_pk=self.group.pk,
                         quarter=1, copy_lesson_pk=self.lesson.pk)
        other = Student.objects.create(class_pk=self.group, contacts=[])
        other.subjects_pk.add(self.subject)
        for patch in ({'lesson_pk': copy['pk']}, {'student_pk': other.pk}, {'value': 'x' * 2001}):
            response = self.client.post('/interface/change_penalty',
                {**params, 'action': 'note', 'entry_pk': ids[0], 'value': 'No', **patch},
                content_type='application/json')
            self.assertEqual(response.status_code, 400)
        lessons = self.client.get('/interface/get_journal').json()['result']['allLessons']
        entries = {row['pk']: row['fields']['penalties'] for row in lessons}
        self.assertEqual(entries[copy['pk']], [])
        self.assertEqual([e['in_memo'] for e in entries[self.lesson.pk]], [True, False, False])
        self.assertFalse(change('replace', entry_pk=ids[0], value=other.pk)['in_memo'])
        self.assertEqual([(e['note'], e['cancelled']) for e in entries[self.lesson.pk]],
                         [('Note 0', False), ('Edited', True), ('Note 2', False)])
        self.assertFalse(change('restore', entry_pk=ids[1])['cancelled'])
        self.student.subjects_pk.clear()
        self.assertEqual(self.client.post('/interface/change_penalty',
            dict(params, action='add'), content_type='application/json').status_code, 400)

    def test_penalty_batch_all_or_nothing(self):
        self.student.subjects_pk.add(self.subject)
        other = Student.objects.create(class_pk=self.group, contacts=[])
        params = dict(action='add_batch', lesson_pk=self.lesson.pk, rows=[
            dict(student_pk=self.student.pk, note='First'), dict(student_pk=other.pk, note='Second'),
            dict(student_pk=self.student.pk, note='Third')])
        response = self.client.post('/interface/change_penalty', params, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.lesson.lessonpenalty_set.exists())
        other.subjects_pk.add(self.subject)
        entries = self.post('change_penalty', **params)
        self.assertEqual([e['note'] for e in entries], ['First', 'Second', 'Third'])
        self.assertEqual(self.lesson.lessonpenalty_set.filter(student=self.student).count(), 2)
        self.post('change_penalty', lesson_pk=self.lesson.pk, student_pk=other.pk,
                  entry_pk=entries[1]['pk'], action='cancel')
        self.assertEqual(self.lesson.lessonpenalty_set.filter(cancelled=False).count(), 2)

    def test_penalty_select_is_idempotent_and_cancel_removes_point(self):
        self.student.subjects_pk.add(self.subject)
        params = dict(lesson_pk=self.lesson.pk, student_pk=self.student.pk)
        entry = self.post('change_penalty', **params, action='select')
        self.assertEqual(self.post('change_penalty', **params, action='select'), entry)
        self.post('change_penalty', **params, action='cancel', entry_pk=entry['pk'])
        self.assertFalse(self.lesson.lessonpenalty_set.filter(cancelled=False).exists())

    def test_confirm_cleanup_of_old_homework(self):
        from interface.homework import stage
        from uuid import uuid4
        owner = str(uuid4())
        self.subject.classes_pk.add(self.group)
        label = '+ ДЗ к след. \u2068уроку\u2069'
        day = self.lesson.date.isoformat()
        for original, incoming, expected in [
            (label, '', ''), ('Задача ' + label, 'Задача', 'Задача'), ('', 'Задача', ''),
            ('Моя правка ' + label, 'Задача', 'Моя правка ' + label),
        ]:
            self.lesson.homework = original
            self.lesson.save(update_fields=['homework'])
            report = stage(owner, 'sync', {'status': 'ready', 'tables': [{
                'group': '7А', 'subject': 'Предмет', 'lessons': [{
                    'date': day, 'task': incoming, 'emptyHomework': not incoming,
                }],
            }]})
            token = report['tables'][0]['lessons'][0]['assignment']['token']
            row = dict(lesson=self.lesson.pk, group=self.group.pk, subject=self.subject.pk, date=day, token=token)
            for before in ('устарело', original, original):
                result = self.client.post('/interface/dnevnik', {
                    'action': 'apply', 'changes': [], 'tasks': [dict(row, before=before)],
                }, content_type='application/json', HTTP_X_DIARY_SESSION=owner, HTTP_ORIGIN='http://127.0.0.1')
                self.assertEqual(result.status_code, 200)
                self.lesson.refresh_from_db()
                self.assertEqual(self.lesson.homework, original if before == 'устарело' else expected)

    def test_import_homework_new_lesson_and_repeat(self):
        from interface.homework import stage
        from uuid import uuid4
        owner = str(uuid4())
        self.subject.classes_pk.add(self.group)
        report = stage(owner, 'sync', {'status': 'ready', 'tables': [{
            'group': '7А', 'subject': 'Предмет', 'lessons': [{
                'date': '2026-09-02', 'task': 'Упражнение', 'files': [{'name': 'task.txt', 'data': 'YWJj'}],
            }],
        }]})
        assignment = report['tables'][0]['lessons'][0]['assignment']
        self.assertNotIn('YWJj', str(report))
        row = dict(lesson=-1, group=self.group.pk, subject=self.subject.pk, date='2026-09-02')

        def apply(session, new):
            return self.client.post('/interface/dnevnik', {
                'action': 'apply', 'lessons': [dict(row, quarter=1)] if new else [], 'changes': [],
                'tasks': [dict(row, token=assignment['token'])],
            }, content_type='application/json', HTTP_X_DIARY_SESSION=session, HTTP_ORIGIN='http://127.0.0.1')

        self.assertEqual(apply(str(uuid4()), True).status_code, 409)
        self.assertEqual(apply(owner, True).status_code, 200)
        lesson = Lesson.objects.get(date=row['date'])
        row['lesson'] = lesson.pk
        self.assertEqual(lesson.homework, 'Упражнение')
        lesson.homework = 'Местный текст'
        lesson.save()
        self.assertEqual(apply(owner, False).status_code, 200)
        lesson.refresh_from_db()
        self.assertEqual(lesson.homework, 'Местный текст')
        self.assertFalse(lesson.files_pk.exists())
        file = lesson.homework_files_pk.get()
        # Simulate the layout used before homework got its own field.
        lesson.homework_files_pk.clear()
        lesson.files_pk.add(file)
        other = lesson.files_pk.create(file=SimpleUploadedFile('lesson.txt', b'other'))
        for _ in range(2):
            task = apply(owner, False).json()['result']['tasks'][str(lesson.pk)]
            self.assertEqual(task['files'], {str(file.pk): file.file.name})
            self.assertEqual(lesson.homework_files_pk.get().pk, file.pk)
        self.assertEqual(set(lesson.files_pk.all()), {file, other})
        self.post('delete_lesson_file', file_pk=file.pk)
        self.assertEqual(lesson.homework_files_pk.get(), file)
        response = self.client.get('/mediafiles/' + file.file.name)
        self.addCleanup(response.close)
        self.assertEqual(b''.join(response.streaming_content), b'abc')

    def test_editable_memo(self):
        from io import BytesIO
        from xml.etree import ElementTree
        from zipfile import ZipFile
        from django.contrib.auth import get_user_model
        get_user_model().objects.create(username='example', first_name='Георгий',
                                        last_name='Примеров', is_staff=True)
        self.assertEqual(self.client.get('/interface/memo_profile').json()['result']['surname'], 'Примеров')
        response = self.client.post('/interface/memo_docx', {
            'recipient': 'Директору', 'school': 'Школа', 'director': 'Адресату',
            'title': 'Докладная', 'body': 'A < B & C', 'date': '01.09.2026', 'signature': 'Примеров Г. Ю.',
        })
        self.assertEqual(response.status_code, 200)
        with ZipFile(BytesIO(response.content)) as doc:
            root = ElementTree.fromstring(doc.read('word/document.xml'))
        ns = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        self.assertEqual([p.get(ns+'val') for p in root.iter(ns+'jc')],
                         ['right', 'right', 'right', 'center', 'both', 'left'])
        self.assertIn('A < B & C', ''.join(root.itertext()))
        self.assertIn('____________  Примеров Г. Ю.', ''.join(root.itertext()))

    def test_csv_apply_is_atomic_scoped_and_idempotent(self):
        self.student.subjects_pk.add(self.subject)
        params = dict(lesson_pk=self.lesson.pk, graph=self.homework.pk, group=self.group.pk,
                      subject=self.subject.pk, date='2026-09-01', label='Д/Р')
        cell = dict(student=self.student.pk, before='', value='2')

        def rejected(cells, **patch):
            response = self.client.post('/interface/import_yandex', {**params, **patch, 'cells': cells},
                                        content_type='application/json')
            self.assertEqual(response.status_code, 400)

        rejected([cell, cell])
        rejected([cell], graph=None)
        rejected([cell], graph=self.graph.pk, label='Р/У')
        rejected([cell], group=self.group.pk + 1)
        rejected([cell, dict(cell, student=self.student.pk + 1)])
        self.assertFalse(self.homework.scores_pk.exists())
        for _ in range(2):
            self.post('import_yandex', **params, cells=[cell])
        saved = self.homework.scores_pk.get()
        self.assertEqual(saved.score, '2')
        saved.note = 'Keep'
        saved.save()
        rejected([dict(cell, value='4', before='2')])
        rejected([dict(cell, value='4', before='3', replace=True)])
        self.post('import_yandex', **params, cells=[dict(cell, value='4', before='2', replace=True)])
        saved.refresh_from_db()
        self.assertEqual((saved.score, saved.note), ('4', 'Keep'))
        self.graph.scores_pk.create(student_pk=self.student, score='Н')
        rejected([dict(cell, value='5', before='4', replace=True)])

    def test_collection_formats(self):
        lessons = self.client.get('/interface/get_all_lessons').json()['result']
        self.assertEqual(lessons[0]['fields']['date'], '2026-09-01')
        graphs = self.client.get('/interface/get_all_graphs').json()['result']
        self.assertEqual(graphs[str(self.graph.pk)]['label'], 'Р/У')
        self.assertIn('no-store', self.client.get('/interface/get_all_classes')['Cache-Control'])

    def test_confirm_import_is_atomic_and_preserves_notes(self):
        from data.diary_import import Conflict, apply_changes
        self.student.subjects_pk.add(self.subject)
        cell = self.graph.scores_pk.create(student_pk=self.student, score='3', note='Keep')
        new = dict(lesson=self.lesson.pk, date='2026-09-01', group=self.group.pk,
                   subject=self.subject.pk, graph=None, label='ОТВ',
                   cells=[dict(student=self.student.pk, before='', value='5')])
        old = dict(new, graph=self.graph.pk, label='Р/У',
                   cells=[dict(student=self.student.pk, before='2', value='4')])
        with self.assertRaises(Conflict):
            apply_changes([new, old])
        self.assertFalse(self.lesson.graphs_pk.filter(label='ОТВ').exists())
        old['cells'][0]['before'] = '3'
        apply_changes([new, old])
        cell.refresh_from_db()
        self.assertEqual((cell.score, cell.note), ('4', 'Keep'))
        self.assertEqual(self.lesson.graphs_pk.get(label='ОТВ').scores_pk.get().score, '5')
        with self.assertRaises(Conflict):
            apply_changes([new])

    def test_confirm_rejects_homework_absence_and_foreign_students(self):
        from data.diary_import import Conflict, apply_changes
        item = dict(lesson=self.lesson.pk, date='2026-09-01', group=self.group.pk,
                    subject=self.subject.pk, graph=self.homework.pk, label='Д/Р',
                    cells=[dict(student=self.student.pk, before='', value='4')])
        with self.assertRaises(Conflict):
            apply_changes([item])
        self.student.subjects_pk.add(self.subject)
        item['cells'][0]['value'] = 'Н'
        with self.assertRaises(Conflict):
            apply_changes([item])
        self.assertFalse(self.homework.scores_pk.exists())

    def test_marks_and_notes(self):
        self.student.subjects_pk.add(self.subject)
        params = dict(student_pk=self.student.pk, graph_pk=self.graph.pk)
        note = self.post('update_score_note', **params, value='Заметка')
        params['lesson_pk'] = self.lesson.pk
        for value in ['5', 'н']:
            result = self.post('update_score_score', **params, value=value)
            self.assertEqual([r['graph_pk'] for r in result], [self.graph.pk])
            self.assertEqual(result[0]['score']['pk'], note['pk'])
            self.assertEqual(result[0]['score']['fields']['note'], 'Заметка')
        result = self.post('update_score_score', **params, value='Б')
        self.assertEqual(len(result), 2)
        self.assertEqual(Score.objects.filter(score='Б').count(), 2)

    def test_lesson_updates_and_copy(self):
        pk = self.lesson.pk
        self.post('update_lesson_date', lesson_pk=pk, value='2026-09-05')
        self.post('toggle_lesson_change_notebooks', lesson_pk=pk)
        self.post('update_lesson_theme_fact', lesson_pk=pk, value='Факт')
        reason = 'Праздничный день\nЗанятие по новому расписанию'
        self.post('update_lesson_transfer_reason', lesson_pk=pk, value=reason)
        snapshot = self.client.get('/interface/get_journal').json()['result']['allLessons'][0]['fields']
        self.assertEqual(snapshot['transfer_reason'], reason)
        self.assertEqual(snapshot['theme'], self.lesson.theme)
        self.assertEqual(snapshot['theme_fact'], 'Факт')
        copy = self.post('create_lesson', subject_pk=self.subject.pk, class_pk=self.group.pk,
                         quarter=2, copy_lesson_pk=pk)['fields']
        self.assertEqual(copy['date'], '2026-09-05')
        self.assertTrue(copy['change_notebooks'])
        self.assertEqual(copy['tasks'], self.lesson.tasks)
        self.assertEqual(copy['graphs_pk'], [])
        self.assertEqual(copy['theme_fact'], '')
        self.assertIsNone(copy['transfer_reason'])
        self.post('update_lesson_transfer_reason', lesson_pk=pk, value='')
        self.lesson.refresh_from_db()
        self.assertIsNone(self.lesson.transfer_reason)

    def test_inheritance_and_snapshot(self):
        pupils = {}
        for value in ('Н', 'п', 'д', '-', '5', 'Б', 'О', ''):
            pupil = Student.objects.create(class_pk=self.group, contacts=[])
            pupils[value] = pupil.pk
            self.graph.scores_pk.create(student_pk=pupil, score=value, note='private')
        self.homework.scores_pk.create(student_pk_id=pupils['д'], score='П')
        other = Lesson.objects.create(subject_pk=self.subject, class_pk=self.group,
                                      quarter=1, date=date(2026, 9, 2))
        other.graphs_pk.create(label='ОТВ').scores_pk.create(student_pk=self.student, score='Н')
        for label, marks in [('ОТВ', 'Нпд-'), ('Д/Р', 'п-'), ('К/Р', 'Нпд-')]:
            graph = self.post('create_lesson_graph', lesson_pk=self.lesson.pk, graph_label=label)
            expected = {str(pupils[m]): {'score': m, 'note': ''} for m in marks}
            self.assertEqual(graph['fields']['scores'], expected)
            self.assertEqual(len(graph['fields']['scores_pk']), len(marks))
            snapshot = self.client.get('/interface/get_journal').json()['result']
            self.assertEqual(snapshot['allGraphs'][str(graph['pk'])]['scores'], expected)
            self.assertIn(graph['pk'], snapshot['allLessons'][0]['fields']['graphs_pk'])
            self.assertNotIn('contacts', snapshot['allStudents'][0]['fields'])

    def test_homework_exclusions_preserve_existing_grade(self):
        self.student.subjects_pk.add(self.subject)
        self.homework.scores_pk.create(student_pk=self.student, score='5')
        for mark in ('Н', 'д', 'Д', 'н'):
            self.post('update_score_score', lesson_pk=self.lesson.pk, graph_pk=self.graph.pk,
                      student_pk=self.student.pk, value=mark)
            self.assertEqual(self.homework.scores_pk.get().score, '5')
            self.assertEqual(self.graph.scores_pk.get().score, mark)

    def test_graph_creation_and_deletion(self):
        params = dict(lesson_pk=self.lesson.pk, graph_label='ОТВ')
        graph = self.post('create_lesson_graph', **params)
        self.assertEqual(graph['fields']['critics'], [])
        self.assertEqual(self.post('delete_lesson_graph', **params), graph['pk'])

    def test_invalid_graph_labels_are_rejected(self):
        for label in ('123456789', '   ', None):
            for method, params in [
                ('create_lesson_graph', dict(lesson_pk=self.lesson.pk, graph_label=label)),
                ('update_graph_label', dict(graph_pk=self.graph.pk, value=label)),
            ]:
                response = self.client.post('/interface/' + method, params, content_type='application/json')
                self.assertEqual(response.status_code, 400)
        self.graph.refresh_from_db()
        self.assertEqual(self.graph.label, 'Р/У')
        self.assertEqual(self.lesson.graphs_pk.count(), 2)

    def test_graph_labels_allow_eight_characters(self):
        from data.diary_import import Conflict, apply_changes
        from data.models import Graph, WorkWeight

        self.assertEqual(Graph._meta.get_field('label').max_length, 8)
        self.assertEqual(WorkWeight._meta.get_field('label').max_length, 8)
        label = '12345678'
        WorkWeight.objects.create(label=label, weight=2)
        graph = self.post('create_lesson_graph', lesson_pk=self.lesson.pk, graph_label=label)
        self.assertEqual(graph['fields']['label'], label)
        self.assertEqual(graph['fields']['weight'], 2)
        self.post('update_graph_label', graph_pk=graph['pk'], value=label)
        self.assertEqual(Graph.objects.get(pk=graph['pk']).label, label)

        self.student.subjects_pk.add(self.subject)
        import_label = '87654321'
        item = dict(lesson=self.lesson.pk, date='2026-09-01', group=self.group.pk,
                    subject=self.subject.pk, graph=None, label=import_label, cells=[])
        created = apply_changes([item])[0]
        self.assertEqual(created['label'], import_label)
        with self.assertRaises(Conflict):
            apply_changes([dict(item, label=import_label + '9')])
        self.assertFalse(self.lesson.graphs_pk.filter(label=import_label + '9').exists())

    def test_attachments(self):
        with TemporaryDirectory() as directory, self.settings(MEDIA_ROOT=directory):
            for kind, owner in [('graph', self.graph), ('lesson', self.lesson)]:
                response = self.client.post(f'/interface/upload_{kind}_files', {
                    f'{kind}_pk': owner.pk, 'file_2': SimpleUploadedFile('test.txt', b'test'),
                })
                pk = response.json()['result'][0]['pk']
                self.assertTrue(owner.files_pk.filter(pk=pk).exists())
                self.post(f'delete_{kind}_file', file_pk=pk)
                self.assertFalse(owner.files_pk.exists())

    def test_homework_attachments_are_scoped_to_lesson(self):
        with TemporaryDirectory() as directory, self.settings(MEDIA_ROOT=directory):
            result = self.client.post('/interface/upload_homework_files', {
                'lesson_pk': self.lesson.pk, 'file_0': SimpleUploadedFile('task.txt', b'abc'),
            }).json()['result']
            pk = result[0]['pk']
            fields = self.client.get('/interface/get_journal').json()['result']['allLessons'][0]['fields']
            self.assertEqual(fields['homework_files_pk'], [pk])
            self.assertEqual(fields['files_pk'], [])
            for endpoint, lesson in [('lesson', self.lesson.pk), ('homework', self.lesson.pk + 1)]:
                response = self.client.post(f'/interface/delete_{endpoint}_file',
                    {'file_pk': pk, 'lesson_pk': lesson}, content_type='application/json')
                self.assertEqual(response.status_code, 400)
            self.assertEqual(self.lesson.homework_files_pk.get().pk, pk)
            with self.captureOnCommitCallbacks(execute=True):
                self.post('delete_homework_file', file_pk=pk, lesson_pk=self.lesson.pk)
            self.assertFalse(self.lesson.homework_files_pk.exists())

    def test_empty_snapshot_skips_unlinked_graphs(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from data.snapshot import journal

        self.lesson.delete()
        with CaptureQueriesContext(connection) as queries:
            snapshot = journal()
        self.assertEqual(snapshot['allLessons'], [])
        self.assertEqual(snapshot['allGraphs'], {})
        self.assertEqual(snapshot['finalGrades'], {})
        self.assertEqual(sum(q['sql'].startswith('SELECT') for q in queries), 8)

    def test_snapshot_shared_graph_and_orphans(self):
        from data.snapshot import journal
        from data.models import Graph

        other = Lesson.objects.create(subject_pk=self.subject, class_pk=self.group,
                                      quarter=1, date=date(2026, 9, 2))
        other.graphs_pk.add(self.graph)
        orphan = Graph.objects.create(label='ОТВ')
        orphan.scores_pk.create(student_pk=self.student, score='2')
        self.graph.scores_pk.create(student_pk=self.student, score='5')
        snapshot = journal()
        self.assertNotIn(orphan.pk, snapshot['allGraphs'])
        self.assertEqual(snapshot['allGraphs'][self.graph.pk]['scores'],
                         {self.student.pk: {'score': '5', 'note': ''}})
        self.assertTrue(all(self.graph.pk in row['fields']['graphs_pk'] for row in snapshot['allLessons']))

    def test_new_columns_import_uses_batch_inserts_across_rosters(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from data.diary_import import apply_changes

        changes = []
        for i in range(8):
            group = Class.objects.create(title=str(i))
            student = Student.objects.create(class_pk=group, contacts=[])
            student.subjects_pk.add(self.subject)
            lesson = Lesson.objects.create(subject_pk=self.subject, class_pk=group,
                                           quarter=1, date=self.lesson.date)
            changes.append(dict(lesson=lesson.pk, date=lesson.date.isoformat(), group=group.pk,
                                subject=self.subject.pk, graph=None, label='Р/У',
                                cells=[dict(student=student.pk, before='', value='4')]))
        with CaptureQueriesContext(connection) as queries:
            result = apply_changes(changes)
        for change, column in zip(changes, result, strict=True):
            student = change['cells'][0]['student']
            self.assertEqual(column['lesson'], change['lesson'])
            self.assertTrue(Score.objects.filter(graph=column['graph'], graph__lesson=change['lesson'],
                                                student_pk_id=student, score='4').exists())
        writes = sum(q['sql'].startswith('INSERT') for q in queries)
        reads = sum(q['sql'].startswith('SELECT') for q in queries)
        self.assertEqual((writes, reads), (4, 5))

    def test_import_reads_in_batches_and_rejects_shared_records(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from data.diary_import import apply_changes, Conflict

        self.student.subjects_pk.add(self.subject)
        columns = [self.lesson.graphs_pk.create(label=str(i)) for i in range(8)]
        changes = []
        for graph in columns:
            graph.scores_pk.create(student_pk=self.student, score='3')
            changes.append(dict(lesson=self.lesson.pk, date='2026-09-01', group=self.group.pk,
                                subject=self.subject.pk, graph=graph.pk, label=graph.label,
                                cells=[dict(student=self.student.pk, before='3', value='4')]))
        with CaptureQueriesContext(connection) as queries:
            apply_changes(changes)
        self.assertLessEqual(sum(q['sql'].startswith('SELECT') for q in queries), 7)
        changes[0]['cells'][0].update(before='4', value='5')
        shared = columns[0].scores_pk.get()
        self.graph.scores_pk.add(shared)
        with self.assertRaises(Conflict):
            apply_changes(changes[:1])
        self.graph.scores_pk.remove(shared)
        other = Lesson.objects.create(subject_pk=self.subject, class_pk=self.group,
                                      quarter=1, date=date(2026, 9, 2))
        other.graphs_pk.add(columns[0])
        with self.assertRaises(Conflict):
            apply_changes(changes[:1])
        shared.refresh_from_db()
        self.assertEqual(shared.score, '4')

    def test_notes_survive_score_updates_without_weight_fields(self):
        self.student.subjects_pk.add(self.subject)
        from data.models import WorkWeight
        WorkWeight.objects.filter(label='Р/У').update(weight=2.5)
        params = dict(lesson_pk=self.lesson.pk, graph_pk=self.graph.pk, student_pk=self.student.pk)
        self.post('update_score_note', **params, value='test')
        result = self.post('update_score_score', **params, value='5')
        self.assertNotIn('weight', result[0]['score']['fields'])
        self.assertEqual(result[0]['score']['fields']['note'], 'test')
        graph = self.client.get('/interface/get_journal').json()['result']['allGraphs'][str(self.graph.pk)]
        self.assertEqual(graph['weight'], 2.5)
        self.assertEqual(graph['scores'][str(self.student.pk)], {'score': '5', 'note': 'test'})
        self.assertNotIn('weight', graph['scores'][str(self.student.pk)])

    def test_update_weight_endpoint_is_removed(self):
        response = self.client.post(
            '/interface/update_weight',
            dict(lesson_pk=self.lesson.pk, graph_pk=self.graph.pk, value=2),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.graph.scores_pk.count(), 0)

    def test_admin_permissions_and_lists(self):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Permission
        self.assertEqual(self.client.get('/admin/').status_code, 302)
        user = get_user_model().objects.create(username='staff', is_staff=True)
        user.user_permissions.add(Permission.objects.get(codename='view_student'))
        self.client.force_login(user)
        dashboard = self.client.get('/admin/')
        self.assertTemplateUsed(dashboard, 'admin/index.html')
        self.assertContains(dashboard, '/admin/data/student/')
        self.assertNotContains(dashboard, 'journal/admin.css')
        self.assertNotContains(dashboard, '/admin/data/student/add/')
        self.assertEqual(self.client.get('/admin/data/student/add/').status_code, 403)
        user.is_superuser = True
        user.save()
        self.graph.scores_pk.create(student_pk=self.student, score='5')
        for model in ('class', 'subject', 'student', 'lesson', 'graph', 'file', 'score', 'theme'):
            for suffix in ('', 'add/'):
                response = self.client.get(f'/admin/data/{model}/{suffix}')
                self.assertEqual(response.status_code, 200)
        response = self.client.post('/admin/data/student/add/', {
            'enrollments-TOTAL_FORMS': '0', 'enrollments-INITIAL_FORMS': '0',
            'class_pk': self.group.pk, 'subjects_pk': [self.subject.pk],
            'firstname': 'Тест', 'lastname': 'Пример', 'contacts': '[]', '_save': '1',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Student.objects.get(lastname='Пример').contacts, [])
        self.assertContains(self.client.get('/admin/data/student/', {'q': 'пример ТЕСТ'}), 'Пример Тест')
        self.assertNotContains(self.client.get('/admin/data/student/', {'q': '.*'}), 'Пример Тест')

    def test_import_preserves_notes_and_reports_work_weight(self):
        from data.diary_import import apply_changes
        from data.models import WorkWeight
        self.student.subjects_pk.add(self.subject)
        cell = self.graph.scores_pk.create(student_pk=self.student, score='4', note='Keep')
        changes = apply_changes([dict(
            lesson=self.lesson.pk, date='2026-09-01', group=self.group.pk,
            subject=self.subject.pk, graph=self.graph.pk, label='Р/У',
            cells=[dict(student=self.student.pk, before='4', value='5')],
        )])
        self.assertEqual(changes[0]['scores'][self.student.pk], {'score': '5', 'note': 'Keep'})
        cell.refresh_from_db()
        self.assertEqual((cell.score, cell.note), ('5', 'Keep'))
        WorkWeight.objects.filter(label='ОТВ').update(weight=3)
        item = dict(lesson=self.lesson.pk, date='2026-09-01', group=self.group.pk,
                    subject=self.subject.pk, graph=None, label='ОТВ',
                    cells=[dict(student=self.student.pk, before='', value='4')])
        created = apply_changes([item])[0]
        self.assertEqual(created['weight'], 3)
        self.assertEqual(created['scores'][self.student.pk], {'score': '4', 'note': ''})
        snapshot = self.client.get('/interface/get_journal').json()['result']
        self.assertEqual(snapshot['allGraphs'][str(created['graph'])]['weight'], 3)

    def test_work_weight_applies_to_all_similar_graphs(self):
        from data.models import WorkWeight
        WorkWeight.objects.filter(label='Р/У').update(weight=2.5)
        created = self.post('create_lesson_graph', lesson_pk=self.lesson.pk, graph_label='ОТВ')
        self.assertEqual(created['fields']['weight'], 1)
        WorkWeight.objects.filter(label='ОТВ').update(weight=0)
        WorkWeight.objects.filter(label='Р/У').update(weight=3)
        another = self.lesson.graphs_pk.create(label='р/у')
        snapshot = self.client.get('/interface/get_journal').json()['result']['allGraphs']
        self.assertEqual(snapshot[str(self.graph.pk)]['weight'], 3)
        self.assertEqual(snapshot[str(another.pk)]['weight'], 3)
        self.assertEqual(snapshot[str(created['pk'])]['weight'], 0)
        self.assertEqual(self.lesson.graphs_pk.create(label='XYZ').pk is not None, True)

    def test_final_grades_are_derived_and_read_only(self):
        from data.models import FinalGrade, WorkWeight

        self.subject.classes_pk.add(self.group)
        self.student.subjects_pk.add(self.subject)
        legacy = FinalGrade.objects.create(class_pk=self.group, student_pk=self.student, subject_pk=self.subject,
                                           year=2026, period='q1', grade=1)
        response = self.client.post('/interface/update_final_grade', {
            'class_pk': self.group.pk, 'student_pk': self.student.pk, 'subject_pk': self.subject.pk,
            'year': 2026, 'period': 'q1', 'grade': 5,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 404)

        def grades():
            return self.client.get('/interface/get_journal').json()['result']['finalGrades']

        self.assertEqual(grades(), {})
        key = f'{self.group.pk}:{self.subject.pk}'
        pupil = str(self.student.pk)
        WorkWeight.objects.filter(label='Р/У').update(weight=0.2)
        WorkWeight.objects.filter(label='Д/Р').update(weight=0.3)
        self.graph.scores_pk.create(student_pk=self.student, score='4')
        self.homework.scores_pk.create(student_pk=self.student, score='5')
        self.assertEqual(grades(), {f'2026:{key}:q1': {pupil: 5}})
        WorkWeight.objects.filter(label='Д/Р').update(weight=0.2)
        self.assertEqual(grades(), {f'2026:{key}:q1': {pupil: 4}})
        WorkWeight.objects.filter(label='Д/Р').update(weight=0)
        for quarter, day, value in [(2, date(2026, 12, 1), '5'), (3, date(2027, 2, 1), '2'),
                                    (4, date(2027, 4, 1), 'Н'), (1, date(2025, 9, 1), '3')]:
            lesson = Lesson.objects.create(subject_pk=self.subject, class_pk=self.group, quarter=quarter, date=day)
            lesson.graphs_pk.create(label='ОТВ').scores_pk.create(student_pk=self.student, score=value)
        for title in ('10А', '11 Б'):
            self.group.title = title
            self.group.save()
            self.assertEqual(grades(), {
                f'2026:{key}:s1': {pupil: 5}, f'2026:{key}:s2': {pupil: 2}, f'2025:{key}:s1': {pupil: 3},
            })
        legacy.refresh_from_db()
        self.assertEqual(legacy.grade, 1)

    def test_class_number_then_letter_across_catalogs(self):
        for title in ['Кружок', '11 ДО', '10А', '6В', '11А', '6А']:
            Class.objects.create(title=title)
        expected = ['6А', '6В', '7А', '10А', '11А', '11 ДО', 'Кружок']
        for method in ['get_catalog', 'get_journal', 'get_all_classes']:
            result = self.client.get('/interface/' + method).json()['result']
            rows = result if isinstance(result, list) else result['allClasses']
            self.assertEqual([row['fields']['title'] for row in rows], expected)

    def test_admin_catalog_refresh(self):
        from django.contrib.auth import get_user_model
        self.client.force_login(get_user_model().objects.create(username='editor', is_staff=True, is_superuser=True))
        response = self.client.post('/admin/data/class/add/', {
            'title': '8Б', 'subjects': [self.subject.pk], 'desks': '[{}]', 'comps': '[{}]', '_save': '1',
        })
        self.assertEqual(response.status_code, 302)
        group = Class.objects.get(title='8Б')
        response = self.client.post('/admin/data/subject/add/', {
            'title': 'Новый', 'classes_pk': [group.pk], '_save': '1',
        })
        self.assertEqual(response.status_code, 302)
        catalog = self.client.get('/interface/get_catalog').json()['result']
        self.assertEqual(len(catalog['allSubjects']), 2)
        for item in catalog['allSubjects']:
            self.assertEqual(item['fields']['classes_pk'], [group.pk])
        self.assertIn(group.pk, [item['pk'] for item in catalog['allClasses']])

    def test_second_group_in_student_admin_keeps_scores_separate(self):
        from django.contrib.auth import get_user_model
        self.client.force_login(get_user_model().objects.create(username='editor', is_staff=True, is_superuser=True))
        group = Class.objects.create(title='7 ДО')
        subject = Subject.objects.create(title='Другой')
        subject.classes_pk.add(group)
        url = f'/admin/data/student/{self.student.pk}/change/'
        self.assertContains(self.client.get(url), 'enrollments-0-group')
        response = self.client.post(url, {
            'class_pk': self.group.pk, 'subjects_pk': [self.subject.pk], 'firstname': 'Тест',
            'lastname': 'Пример', 'contacts': '[]', '_save': '1',
            'enrollments-TOTAL_FORMS': '1', 'enrollments-INITIAL_FORMS': '0',
            'enrollments-0-group': group.pk, 'enrollments-0-subject': subject.pk,
        })
        self.assertEqual(response.status_code, 302)
        students = self.client.get('/interface/get_journal').json()['result']['allStudents']
        self.assertEqual(len(students), 1)
        self.assertEqual(students[0]['fields']['enrollments'], [[group.pk, subject.pk]])
        self.assertFalse(Student.roster(group, self.subject).exists())
        second = Lesson.objects.create(subject_pk=subject, class_pk=group, quarter=1, date=self.lesson.date)
        graph = second.graphs_pk.create(label='ОТВ')
        for lesson, column, grade in [(self.lesson, self.graph, '4'), (second, graph, '5')]:
            self.post('update_score_score', lesson_pk=lesson.pk, graph_pk=column.pk,
                      student_pk=self.student.pk, value=grade)
        self.assertEqual(self.graph.scores_pk.get().score, '4')
        self.assertEqual(graph.scores_pk.get().score, '5')
        duplicate = Student.objects.create(class_pk=group, firstname='Тест', lastname='Пример', contacts=[])
        result = self.client.get('/admin/data/student/', {'group': group.pk, 'same_name': '1'})
        self.assertSetEqual(set(result.context['cl'].result_list), {duplicate, self.student})
        for selected, expected in [(subject, [self.student]), (self.subject, [])]:
            response = self.client.get('/admin/data/student/', {'group': group.pk, 'subject': selected.pk})
            self.assertEqual(list(response.context['cl'].result_list), expected)
        response = self.client.get('/admin/data/class/')
        self.assertEqual(response.context['cl'].result_list.get(pk=group.pk).size, 2)

    def test_subject_order_in_admin_and_journal(self):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Permission

        first = Subject.objects.create(title='Алгебра')
        last = Subject.objects.create(title='Физика')
        url = '/admin/data/subject/'
        user = get_user_model().objects.create(username='editor', is_staff=True)
        user.user_permissions.add(Permission.objects.get(codename='view_subject'))
        self.client.force_login(user)
        self.assertNotContains(self.client.get(url), 'form-0-sort_order')
        values = {'_save': '1', 'form-TOTAL_FORMS': '3', 'form-INITIAL_FORMS': '3'}
        for i, subject in enumerate((first, self.subject, last)):
            values[f'form-{i}-id'] = subject.pk
            values[f'form-{i}-sort_order'] = ('', '2', '1')[i]
        self.assertEqual(self.client.post(url, values).status_code, 403)
        user.user_permissions.add(Permission.objects.get(codename='change_subject'))

        def check_order(*subjects):
            expected = [item.pk for item in subjects]
            forms = self.client.get(url).context['cl'].formset
            self.assertEqual([form.instance.pk for form in forms], expected)
            catalog = self.client.get('/interface/get_journal').json()['result']['allSubjects']
            self.assertEqual([item['pk'] for item in catalog], expected)
            legacy = self.client.get('/interface/get_all_subjects').json()['result']
            self.assertEqual([item['pk'] for item in legacy], expected)
            self.assertNotIn('sort_order', legacy[0]['fields'])

        check_order(first, self.subject, last)
        self.assertEqual(self.client.post(url, values).status_code, 302)
        check_order(last, self.subject, first)
        values['form-2-sort_order'] = '2'
        self.assertEqual(self.client.post(url, values).status_code, 302)
        check_order(self.subject, last, first)
        values['form-1-sort_order'] = values['form-2-sort_order'] = ''
        self.assertEqual(self.client.post(url, values).status_code, 302)
        check_order(first, self.subject, last)

    def test_edit_default_in_standard_admin(self):
        from django.contrib.auth import get_user_model
        from data.models import Graph, WorkWeight
        user = get_user_model().objects.create(username='manager', is_staff=True, is_superuser=True)
        self.client.force_login(user)
        url = '/admin/data/workweight/'
        response = self.client.get(url)
        self.assertTemplateUsed(response, 'admin/change_list.html')
        forms = response.context['cl'].formset
        self.assertEqual(len(forms), 10)
        values = {'_save': '1', 'form-TOTAL_FORMS': '10', 'form-INITIAL_FORMS': '10'}
        for i, form in enumerate(forms):
            values[f'form-{i}-id'] = form.instance.pk
            values[f'form-{i}-weight'] = '2.5' if form.instance.label == 'К/Р' else '1'
        self.assertEqual(self.client.post(url, values).status_code, 302)
        self.assertEqual(WorkWeight.objects.get(label='К/Р').weight, 2.5)
        graph = self.lesson.graphs_pk.create(label='К/Р')
        snapshot = self.client.get('/interface/get_journal').json()['result']['allGraphs']
        self.assertEqual(snapshot[str(graph.pk)]['weight'], 2.5)
        response = self.client.post('/admin/data/graph/add/', {'label': 'К/Р', '_save': '1', 'critics': '[]'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Graph.objects.filter(label='К/Р').exists())
