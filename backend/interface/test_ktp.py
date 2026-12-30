from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from django.test import TestCase
from docx import Document

from data.models import Class, Lesson, Subject
from .ktp import FINAL
from .test_support import SignedInJournal


class KtpTests(SignedInJournal, TestCase):
    def setUp(self):
        super().setUp()
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch('interface.ktp_document.PROGRAMS', root))
        self.enterContext(patch('interface.ktp.localdate', return_value=date(2027, 3, 22)))
        self.subject = Subject.objects.create(title='Информатика')
        self.group = Class.objects.create(title='7А')
        self.other = Class.objects.create(title='7Б')
        self.subject.classes_pk.add(self.group, self.other)
        self.file = root / 'Информатика 7-9.docx'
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
        params = dict(year=2026, band='7-9', subject=self.subject.pk)
        return self.client.post('/interface/ktp', {**params, **extra})

    def test_copy(self):
        original = self.file.read_bytes()
        self.lesson(1, 'Раз')
        self.lesson(2, 'Отмена по приказу № 17-к от 02.09')
        self.lesson(7, 'Два')
        self.lesson(8, 'Три', 'Перемена расписания')
        self.lesson(9, 'Четыре', 'Другая причина')
        self.lesson(10, 'Пять')
        self.lesson(2, 'Два', group=self.other)
        Lesson.objects.create(class_pk=self.group, subject_pk=self.subject, quarter=3,
                              date=date(2027, 2, 3), theme='Шесть')
        data = self.post().json()
        self.assertFalse(data['missing'])
        rows = data['tables'][0]['rows']
        self.assertEqual(len(rows), 6)
        self.assertNotIn('change', rows[0]['values'][0])
        self.assertEqual([r['values'][0]['change']['note'] for r in rows[1:]],
                         ['', 'Перемена расписания', 'Другая причина', '', ''])
        self.assertEqual(rows[-1]['values'][0]['change']['fact'], '03.02')
        result = self.post(version=data['version'], confirm=['7а:1', '7а:2']).content
        t = Document(BytesIO(result)).tables[0]
        self.assertEqual([t.cell(i, 3).text for i in range(3, 9)],
                         ['', '07.09', '08.09', '', '10.09', '03.02'])
        self.assertEqual(t.cell(4, 4).text, '')
        self.assertEqual(t.cell(5, 4).text, 'Перемена расписания')
        self.assertEqual(t.cell(4, 7).text, 'Текст')
        self.assertEqual(original, self.file.read_bytes())
        with ZipFile(BytesIO(original)) as a, ZipFile(BytesIO(result)) as b:
            self.assertEqual([name for name in a.namelist() if a.read(name) != b.read(name)],
                             ['word/document.xml'])
        self.lesson(12, 'Шесть')
        self.assertEqual(self.post(version=data['version']).status_code, 409)

    def test_orders_and_no_changes(self):
        self.lesson(1, 'Отмена')
        self.lesson(2, 'Отмена (приказ №\u00a0123/1 от 02.09)')
        self.lesson(3, 'Отмена', '№45-к')
        self.lesson(4, 'Отмена № 26')
        self.lesson(5, 'Отмена', fact='По приказу №17 от 05.09')
        self.lesson(6, 'Отмена по приказу №')
        self.lesson(7, 'Три')
        self.lesson(7, 'Три')
        self.lesson(8, '')
        data = self.post().json()
        self.assertEqual(len(data['missing']), 1)
        self.assertIn('06.09', data['missing'][0])
        self.assertTrue(any('дубль' in s for s in data['checks']))
        self.assertTrue(any('Без темы' in s for s in data['checks']))
        self.assertEqual(self.post(version=data['version']).content, self.file.read_bytes())
        self.assertEqual(self.post(band='6-9').status_code, 400)

    def test_final(self):
        self.lesson(2, 'Два')
        self.lesson(8, FINAL)
        data = self.post().json()
        self.assertEqual(len(data['finals']), 1)
        for ids, expected in [([], ''), (['7а:2'], '08.09')]:
            result = self.post(version=data['version'], confirm=ids)
            table = Document(BytesIO(result.content)).tables[0]
            self.assertEqual(table.cell(5, 3).text, expected)
        doc = Document(self.file)
        doc.tables[0].cell(6, 3).text = '08.09'
        doc.save(self.file)
        self.assertNotIn('change', self.post().json()['tables'][0]['rows'][2]['values'][0])
        self.assertEqual(self.post(version=data['version']).status_code, 409)

    def test_all_bands(self):
        self.lesson(2, 'Два')
        self.lesson(3, 'Три', group=self.other)
        for subject, band, grades in [('Информатика', '6', [6]), ('Информатика', '7-9', [7, 8, 9]),
                                      ('Информатика', '10-11', [10, 11]), ('Математика', '6', [6])]:
            self.subject.title = subject
            self.subject.save()
            self.group.title, self.other.title = f'{grades[0]}А', f'{grades[0]}Б'
            self.group.save()
            self.other.save()
            doc = Document()
            for grade in grades:
                table = doc.add_table(rows=5, cols=8)
                for start, letter in [(2, 'А'), (5, 'Б')]:
                    table.cell(1, start).merge(table.cell(1, start+2)).text = f'{grade}{letter}'
                    for i, title in enumerate(['План', 'Факт', 'Примечание'], start):
                        table.cell(2, i).text = title
                for i, topic in enumerate(['Два', 'Три'], 3):
                    for j, value in enumerate([str(i), topic, '02.09', '', '', '03.09']):
                        table.cell(i, j).text = value
            doc.save(self.file.with_name(f'{subject} {band}.docx'))
            data = self.post(band=band).json()
            self.assertEqual(len(data['tables']), len(grades))
            tables = Document(BytesIO(self.post(band=band, version=data['version']).content)).tables
            self.assertEqual(tables[0].cell(3, 3).text, '02.09')
            self.assertEqual(tables[0].cell(4, 6).text, '03.09')
            self.assertEqual(tables[0].cell(3, 6).text, '')
            for table in tables[1:]:
                self.assertEqual(table.cell(3, 3).text, '')
        self.assertEqual(self.post(band='7-9').status_code, 400)
