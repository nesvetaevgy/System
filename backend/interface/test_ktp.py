from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from django.test import TestCase
from docx import Document

from data.models import Class, Lesson, Subject
from .ktp import CHANGE, FINAL, URGENT
from .test_support import SignedInJournal


class KtpTests(SignedInJournal, TestCase):
    def setUp(self):
        super().setUp()
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch('interface.ktp_document.PROGRAMS', root))
        self.enterContext(patch('interface.ktp.localdate', return_value=date(2026, 9, 22)))
        self.subject = Subject.objects.create(title='Тест')
        self.group = Class.objects.create(title='7А')
        self.other = Class.objects.create(title='7Б')
        self.subject.classes_pk.add(self.group, self.other)
        self.file = root / 'Тест 7-9.docx'
        doc = Document()
        doc.add_paragraph('Проверка')
        table = doc.add_table(rows=9, cols=8)
        for start, group in [(2, self.group), (5, self.other)]:
            table.cell(1, start).merge(table.cell(1, start+2)).text = group.title
            for i, title in enumerate(['План', 'Факт', 'Примечание'], start):
                table.cell(2, i).text = title
        for i, topic in enumerate(['Раз', 'Два', 'Три', 'Четыре', 'Пять', 'Шесть'], 1):
            for col, value in enumerate([str(i), topic, f'{i:02}.09', '', '', '01.09', '02.09', 'Текст']):
                table.cell(i+2, col).text = value
        doc.save(self.file)

    def lesson(self, day, topic, reason='', fact='', group=None, quarter=1):
        return Lesson.objects.create(subject_pk=self.subject, class_pk=group or self.group,
                                     date=date(2026, 9, day), quarter=quarter,
                                     theme=topic, theme_fact=fact, transfer_reason=reason)

    def post(self, **extra):
        params = dict(year=2026, period='q1', subject=self.subject.pk, group=self.group.pk)
        return self.client.post('/interface/ktp', {**params, **extra})

    def test_copy(self):
        original = self.file.read_bytes()
        self.lesson(1, 'Раз')
        self.lesson(2, 'Два', 'Приказ №17-к', 'Отмена')
        self.lesson(7, 'Два')
        self.lesson(8, 'Три', CHANGE)
        self.lesson(9, 'Четыре', URGENT)
        self.lesson(10, 'Пять')
        self.lesson(25, 'Шесть')
        self.lesson(2, 'Два', group=self.other)
        self.lesson(12, 'Шесть', quarter=2)
        data = self.post().json()
        self.assertEqual([r['note'] for r in data['rows']],
                         ['', 'Отмена по приказу №17-к', CHANGE, URGENT, 'Смещено'])
        self.assertEqual(len(self.post(skip=1).json()['rows']), 4)
        result = self.post(version=data['version'], confirm=['1', '2']).content
        t = Document(BytesIO(result)).tables[0]
        self.assertEqual([t.cell(i, 3).text for i in range(3, 9)],
                         ['01.09', '07.09', '08.09', '', '10.09', ''])
        self.assertEqual(t.cell(4, 4).text, 'Отмена по приказу №17-к')
        self.assertEqual(t.cell(4, 7).text, 'Текст')
        self.assertEqual(original, self.file.read_bytes())
        with ZipFile(BytesIO(original)) as a, ZipFile(BytesIO(result)) as b:
            self.assertEqual([name for name in a.namelist() if a.read(name) != b.read(name)],
                             ['word/document.xml'])
        self.lesson(12, 'Шесть')
        self.assertEqual(self.post(version=data['version']).status_code, 409)

    def test_review(self):
        self.lesson(1, 'Раз', fact='Отмена')
        self.lesson(2, '')
        self.lesson(3, 'Три')
        self.lesson(3, 'Три')
        self.lesson(8, 'Раз')
        data = self.post().json()
        self.assertEqual(len(data['missing']), 1)
        self.assertFalse(data['rows'])
        self.assertTrue(any('дубль' in s for s in data['checks']))
        self.assertTrue(any('Без темы' in s for s in data['checks']))
        self.assertEqual(self.post(period='s1').status_code, 400)
        self.assertEqual(self.post(group=0).status_code, 400)
        self.assertEqual(self.post(group=Class.objects.create(title='7В').pk).status_code, 400)

    def test_final(self):
        self.lesson(1, 'Раз')
        self.lesson(8, FINAL)
        data = self.post().json()
        self.assertEqual(len(data['finals']), 1)
        for ids, expected in [([], ''), (['1'], '08.09')]:
            result = self.post(version=data['version'], confirm=ids)
            table = Document(BytesIO(result.content)).tables[0]
            self.assertEqual(table.cell(4, 3).text, expected)
        doc = Document(self.file)
        doc.tables[0].cell(6, 3).text = '08.09'
        doc.save(self.file)
        self.assertEqual(len(self.post().json()['rows']), 1)
        self.assertEqual(self.post(version=data['version']).status_code, 409)

    def test_existing_facts_and_unconfirmed_reasons(self):
        doc = Document(self.file)
        doc.tables[0].cell(3, 3).text = '01.09 02.09'
        doc.tables[0].cell(7, 1).text = 'Итоговая контрольная работа'
        doc.tables[0].cell(7, 3).text = '05.09'
        doc.save(self.file)
        self.lesson(1, 'Раз')
        self.lesson(3, 'Два', 'Возможно, перемена расписания')
        self.lesson(6, FINAL)
        data = self.post().json()
        self.assertFalse(data['rows'])
        self.assertTrue(data['finals'])
        self.assertTrue(any('01.09 02.09' in s for s in data['checks']))

    def test_semester(self):
        self.group.title = '10А'
        self.group.save()
        doc = Document(self.file)
        doc.tables[0].cell(1, 2).text = '10А'
        doc.save(self.file.with_name('Тест 10-11.docx'))
        self.lesson(1, 'Раз')
        self.lesson(2, 'Два', quarter=2)
        self.lesson(3, 'Три', quarter=3)
        self.assertEqual(self.post().status_code, 400)
        self.assertEqual(len(self.post(period='s1').json()['rows']), 2)
