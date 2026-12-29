import { Lesson } from '../../types'
import { Local, preview, Source } from './preview'

const lesson = {
    pk: 12, fields: { date: new Date('2026-09-10'), subject_pk: 3, class_pk: 2, graphs_pk: [8, 9] }
} as Lesson
const student = { pk: 1, fields: { lastname: 'Тест', firstname: 'Ученик', class_pk: 2, subjects_pk: [3] } }
const local: Local = {
    allSubjects: [{ pk: 3, fields: { title: 'История', classes_pk: [2] } }],
    allClasses: [{ pk: 2, fields: { title: '7А' } }],
    allStudents: [student], allLessons: [lesson],
    allGraphs: {
        8: { label: 'Р/У', scores: { 1: { score: '4', note: 'note' } }, note: '', files_pk: [] },
        9: { label: 'Д/Р', scores: {}, note: '', files_pk: [] }
    }
}
const source: Source = {
    group: '7 «А»', subject: '7А · История', lessons: [{
        date: '2026-09-10', label: 'Ответ', rows: [{ name: 'Тест Ученик', marks: [], attendance: 'д' }]
    }]
}

test('предлагает новую графу и изменение существующей оценки, исключая Д/Р', () => {
    const { changes } = preview([source], local, {})
    expect(changes.map(c => c.label)).toEqual(['ОТВ', 'Р/У'])
    expect(changes[1].cells).toEqual([{ student: 1, before: '4', value: 'Д' }])
    expect(local.allGraphs[8].scores[1].score).toBe('4')
    expect(lesson.fields.graphs_pk).toEqual([8, 9])
})

test('заморозка исключает отметки при импорте и после разморозки за пропущенный период', () => {
    for (const end of [null, '2026-09-11']) {
        const result = preview([source], { ...local, allStudents: [{
            ...student, fields: { ...student.fields, freezes: [[2, '2026-09-10', end]] },
        }] }, {})
        expect(result.changes.flatMap(item => item.cells)).toEqual([])
    }
})

test('задание и вложение связаны с конкретным занятием', () => {
    const assignment = { text: 'Читать', names: ['task.pdf'], token: 'test' }
    const table = { ...source, lessons: [{ ...source.lessons[0], assignment }] }
    expect(preview([table], local, {}).tasks).toEqual([
        { ...assignment, group: 2, subject: 3, date: '2026-09-10', lesson: 12 },
    ])
})

test('предлагает очистку пустого ДЗ только для старой служебной надписи', () => {
    const before = '+ ДЗ к след. \u2068уроку\u2069'
    const assignment = { text: '', names: [], token: 'empty' }
    const table = { ...source, lessons: [{ ...source.lessons[0], assignment }] }
    const tasks = (homework: string) => preview([table], { ...local,
        allLessons: [{ ...lesson, fields: { ...lesson.fields, homework } }] }, {}).tasks
    expect(tasks(before)[0].before).toBe(before)
    expect(tasks('')).toEqual([])
    expect(tasks('Мой текст ' + before)).toEqual([])
})

test.each([
    ['ИК/Р', 'ИК/Р'],
    ['ИКР', 'ИК/Р'],
    ['ВК/Р', 'ВКР'],
    ['Итоговая контрольная работа', 'ИК/Р'],
    ['Входная контрольная работа', 'ВКР'],
    ['К/Р', 'К/Р'],
])('%s распознаётся как %s, а не как К/Р', (diaryLabel, expected) => {
    const table = { ...source, lessons: [{ ...source.lessons[0], label: diaryLabel }] }
    expect(preview([table], local, {}).changes[0].label).toBe(expected)
})

test('приоритет оценки, прочерк только вне полного списка, пустая ячейка не означает отсутствие', () => {
    const roster = ['Тест Ученик', 'Тест Второй']
    const data = { ...local, allStudents: [student, ...['Второй', 'Третий'].map((firstname, i) =>
        ({ pk: i + 2, fields: { ...student.fields, firstname } }))] }
    const table = { ...source, roster, lessons: [{ ...source.lessons[0], label: 'Р/У',
        rows: [{ name: roster[0], attendance: 'Б', marks: ['5'] }] }] }
    const { changes } = preview([{ ...table, lessons: [...table.lessons,
        { label: 'Д/Р', date: '2026-09-10', rows: [] }] }], data, {})
    expect(changes[0].cells).toEqual([{ student: 1, before: '4', value: '5' },
        { student: 3, before: '', value: '-' }])
    expect(changes[1].cells).toEqual([{ student: 3, before: '', value: '-' }])
    for (const names of [undefined, [], ['Тест Ученик', 'Неизвестный Ученик']]) {
        expect(preview([{ ...table, roster: names }], data, {}).changes[0].cells).toHaveLength(1)
    }
})

test('удаление только при явном составе граф, без оценок и заметок', () => {
    const table = { ...source, roster: ['Тест Ученик'] }
    const marks = { ...local.allGraphs[9], scores: { 1: { score: 'Б', note: '' } } }
    const data = { ...local, allGraphs: { ...local.allGraphs, 9: marks } }
    const result = preview([table], data, {})
    expect(result.removals).toMatchObject([{ graph: 9, label: 'Д/Р', before: { 1: 'Б' } }])
    expect(result.changes.some(item => item.graph === 9)).toBe(false)
    expect(preview([source], data, {}).removals).toEqual([])
    expect(preview([{ ...table, lessons: [{ ...table.lessons[0], label: '10.09' }] }], data, {}).removals).toEqual([])
    for (const extra of [{ note: 'текст' }, { files_pk: [2] }, { has_criteria: true },
        { scores: { 1: { score: '5', note: '' } } }, { scores: { 1: { score: '-', note: 'текст' } } }]) {
        const allGraphs = { ...data.allGraphs, 9: { ...marks, ...extra } }
        expect(preview([table], { ...data, allGraphs }, {}).removals).toEqual([])
    }
})

test('единственная ИК/Р без лишней ОТВ, следующая дата получает только ОТВ', () => {
    const exam = { ...source.lessons[0], label: 'ИКР', rows: [] }
    const plain = { ...exam, label: '10.09', rows: [{ name: 'Тест Ученик', marks: ['5'], attendance: 'Б' }] }
    const table = { ...source, lessons: [plain, exam, { ...plain, date: '2026-09-11', label: '11.09', rows: [] }] }
    const empty = { ...lesson, fields: { ...lesson.fields, graphs_pk: [] } }
    for (const allLessons of [[], [empty]]) {
        const { changes } = preview([table], { ...local, allLessons }, {})
        expect(changes.map(item => item.label)).toEqual(['ИК/Р', 'ОТВ'])
        expect(changes[0].cells[0].value).toBe('5')
    }
    const old = { ...empty, fields: { ...empty.fields, graphs_pk: [8] } }
    const data = { ...local, allLessons: [old], allGraphs: { 8: { ...local.allGraphs[8], label: 'ИКР' } } }
    expect(preview([table], data, {}).changes[0]).toMatchObject({ label: 'ИК/Р', graph: 8 })
    const dateOnly = { ...source, lessons: [{ ...plain, rows: [] }] }
    expect(preview([dateOnly], { ...local, allLessons: [empty] }, {}).changes)
        .toMatchObject([{ label: 'ОТВ', lesson: 12, cells: [] }])
})

test.each(['6А', '6В'])('%s: выбирает математическую группу по предмету', group => {
    const data = { ...local,
        allClasses: [{ pk: 2, fields: { title: `${group} (м)` } }, { pk: 4, fields: { title: group } }],
        allSubjects: [{ pk: 3, fields: { title: 'Математика', classes_pk: [2] } },
            { pk: 5, fields: { title: 'Информатика', classes_pk: [4] } }],
        allLessons: [lesson, { pk: 13, fields: { ...lesson.fields, class_pk: 4, subject_pk: 5 } }]
    }
    const table = { ...source, group, subject: `${group} · Математика` }
    const plan = preview([table], data, {})
    expect(plan.changes[0]).toMatchObject({ group: 2, lesson: 12, cells: [{ student: 1, value: 'Д' }] })
    expect(preview([{ ...table, subject: 'Информатика' }], data, {}).changes[0].group).toBe(4)
    data.allSubjects[0].fields.classes_pk.push(4)
    expect(preview([table], data, {}).unresolved).toHaveLength(1)
})

test('одна дата даёт одно предложение даже без оценок и с несколькими видами работ', () => {
    const column = { date: '2026-09-11', label: 'Ответ', rows: [] }
    const table = { ...source, lessons: [column, { ...column, label: 'Р/У' },
        { ...column, date: '2026-02-31' }, { ...column, date: '2026-11-15', label: '15.11' }] }
    const plan = preview([table, table], { ...local, allLessons: [] }, {})
    expect(plan.missing.map(item => item.fields.quarter)).toEqual([1, 2])
    expect(plan.missing.map(lesson => plan.changes.filter(item => item.lesson === lesson.pk)
        .map(item => item.label))).toEqual([['ОТВ', 'Р/У'], ['ОТВ']])
    expect(preview([{ ...table, group: '7Б' }], local, {}).missing).toHaveLength(0)
    expect(preview([source], local, {}).missing).toHaveLength(0)
})

test('переносит тему и оценку без вида работы в ОТВ только нового занятия', () => {
    const column = { date: '2026-09-11', label: '11.09', theme: 'Дроби',
        rows: [{ name: 'Тест Ученик', marks: ['4'], attendance: '' }] }
    const plan = preview([{ ...source, lessons: [column, column] }], { ...local, allLessons: [] }, {})
    expect(plan.missing[0].fields.theme).toBe('Дроби')
    expect(plan.changes).toHaveLength(1)
    expect(plan.changes[0]).toMatchObject({ label: 'ОТВ', cells: [{ student: 1, value: '4' }] })
})

test('предлагает одну тему для пустого поля и пропускает конфликты', () => {
    const column = { ...source.lessons[0], theme: 'Дроби', label: '', rows: [] }
    const table = { ...source, lessons: [column] }
    expect(preview([table, table], local, {}).themes).toEqual([
        { lesson: 12, group: 2, subject: 3, date: column.date, before: '', theme: 'Дроби' },
    ])
    const other = { ...table, lessons: [{ ...column, theme: 'Сложение' }] }
    expect(preview([table, other], local, {}).themes).toEqual([])
    const filled = { ...lesson, fields: { ...lesson.fields, theme: 'Своя' } }
    expect(preview([table], { ...local, allLessons: [filled] }, {}).themes)
        .toMatchObject([{ before: 'Своя', theme: 'Дроби' }])
    const same = { ...lesson, fields: { ...lesson.fields, theme: 'Дроби' } }
    expect(preview([table], { ...local, allLessons: [same] }, {}).themes).toEqual([])
})

test('не угадывает занятие и ученика при совпадении имён', () => {
    const ambiguous = { ...local, allStudents: [student, { ...student, pk: 2 }],
        allLessons: [lesson, { ...lesson, pk: 13 }] }
    const pending = preview([source], ambiguous, {})
    expect(pending.changes).toHaveLength(0)
    expect(pending.unresolved).toHaveLength(1)
    const mapped = preview([source], ambiguous, { '0:0': { lesson: 12 } })
    expect(mapped.changes[0].cells).toHaveLength(0)
    expect(mapped.warnings).toHaveLength(1)
})
