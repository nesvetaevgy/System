"""Проверка рабочей сборки через локальный nginx с полностью подменённым API."""

from datetime import date, timedelta
from unittest import TestCase

from playwright.sync_api import expect, sync_playwright


ORIGIN = 'http://127.0.0.1'


def snapshot():
    students = [
        {'pk': pk, 'fields': {
            'class_pk': 1, 'subjects_pk': [1], 'lastname': 'Тест', 'firstname': str(pk),
        }} for pk in range(1, 51)
    ]
    lessons = [
        {'pk': pk, 'fields': {
            'class_pk': 1, 'subject_pk': 1, 'quarter': 1, 'graphs_pk': [pk],
            'date': (date(2026, 9, 1) + timedelta(days=pk - 1)).isoformat(),
            'files_pk': [], 'tasks': [], 'puncts': [],
        }} for pk in range(1, 41)
    ]
    return {
        'allSubjects': [{'pk': 1, 'fields': {'title': 'Предмет', 'classes_pk': [1]}}],
        'allClasses': [{'pk': 1, 'fields': {'title': '7А'}}],
        'allStudents': students, 'allLessons': lessons, 'allFiles': {},
        'allGraphs': {item['pk']: {'label': 'Р/У', 'scores': {}, 'weight': 1, 'files_pk': []}
                      for item in lessons},
    }


class TableTest(TestCase):
    def test_table(self):
        data = snapshot()
        errors, writes = [], []

        def intercept(route):
            request = route.request
            if request.method == 'GET':
                if request.url == ORIGIN + '/interface/get_journal':
                    return route.fulfill(json={'ok': True, 'result': data})
                if request.url in (ORIGIN + '/', ORIGIN + '/favicon.png') or request.url.startswith(ORIGIN + '/static/'):
                    return route.continue_()
            if request.method == 'POST' and request.url == ORIGIN + '/interface/update_score_score':
                writes.append(request.post_data_json)
                score = {'pk': 1, 'fields': {'student_pk': 1, 'score': '5', 'note': ''}}
                return route.fulfill(json={'ok': True, 'result': [{'graph_pk': 1, 'score': score}]})
            errors.append('Непредусмотренный запрос')
            route.abort()

        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome')
            context = browser.new_context(service_workers='block')
            context.route('**/*', intercept)
            context.add_init_script("localStorage.setItem('schoolYear', '2026')")
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(error.name))
            page.goto(ORIGIN)
            table = page.locator('#table')
            expect(table.locator('.table-score')).to_have_count(2000)
            for width in (1440, 480):
                page.set_viewport_size({'width': width, 'height': 720})
                for end in (False, True):
                    with self.subTest(width=width, end=end):
                        x, y, offset = table.evaluate("""(table, end) => {
                            table.scrollTo(end ? table.scrollWidth : 0, end ? table.scrollHeight : 0)
                            const rows = table.querySelectorAll('.table-student')
                            const columns = table.querySelectorAll('.table-scores')
                            const cells = columns[end ? columns.length - 1 : 0].children
                            const top = node => node.getBoundingClientRect().top
                            const offsets = Array.from(rows, (row, i) => Math.abs(top(row) - top(cells[i])))
                            return [table.scrollLeft, table.scrollTop, Math.max(...offsets)]
                        }""", end)
                        self.assertEqual((x > 0, y > 0), (end, end))
                        self.assertLessEqual(offset, 1)

            cell = table.locator('.table-score').first
            cell.fill('4')
            cell.press('Escape')
            expect(cell).to_have_value('')
            self.assertFalse(writes)
            cell.fill('5')
            cell.press('Enter')
            expect(table.locator('.mean').first).to_have_text('5,00')
            self.assertEqual(writes, [{'lesson_pk': 1, 'graph_pk': 1, 'student_pk': 1, 'value': '5'}])
            data.update(allLessons=[], allGraphs={})
            page.reload()
            expect(page.locator('.no-lessons')).to_be_visible()
            self.assertFalse(errors)
            browser.close()


if __name__ == '__main__':
    import unittest
    unittest.main()
