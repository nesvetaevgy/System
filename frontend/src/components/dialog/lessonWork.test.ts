import { computeLessonYokes, pointTone } from './lessonYokes'
import { defaultTemplate, memoDraft, memoText } from './memoDraft'
import { Lesson, Student } from '../../types'

const student: Student = { pk: 1, fields: {
    firstname: 'Иван', lastname: 'Примеров', patronymic: 'Иванович', class_pk: 1, subjects_pk: [1],
} }

test('цвет общей суммы баллов на всех границах', () => {
    expect([-3, -2, -1, 0, 1, 2, 3].map(pointTone))
        .toEqual(['red', 'red', 'yellow', 'green', 'green', 'blue', 'blue'])
})

test('ручные начисления, задания и графы суммируются один раз и только на этом уроке', () => {
    const lesson = { pk: 1, fields: { graphs_pk: [2], tasks: [], penalties: [] } } as unknown as Lesson
    const graphs = { 2: { label: 'ОТВ', scores: {}, files_pk: [], note: '' } }
    const calculate = () => computeLessonYokes(graphs, [student], lesson).totals[1]
    expect(calculate()).toBeUndefined()
    lesson.fields.tasks.push({ student_fullname: 'Примеров Иван', uuid: 'test', text: '', answer: '',
        yokes: { 'Р/У': '+2', 'ОТВ': '-1' } })
    expect(calculate()?.total).toBe(1)
    lesson.fields.penalties = [{ pk: 1, student_id: 1, note: '', cancelled: false },
        { pk: 2, student_id: 2, note: '', cancelled: false }]
    expect(calculate()?.total).toBe(0)
    graphs[2].scores = { 1: { score: '-1', note: '' } }
    expect(calculate()?.total).toBe(-1)
    lesson.fields.penalties[0].cancelled = true
    expect(calculate()?.total).toBe(0)
    lesson.fields.tasks = []
    graphs[2].scores = {}
    expect(calculate()).toBeUndefined()
})

test('вступление и имена фиксированы, для файла используются итоговые причины', () => {
    const second = { pk: 2, fields: { ...student.fields, lastname: 'Примерова', firstname: 'Анна' } }
    const draft = memoDraft({ ...defaultTemplate, teacher: 'Тестов Георгий Юрьевич', signature: 'Тестов Г. Ю.' },
        [student, second], '7А', 'Математика', new Date('2026-09-10'), ['', 'Исходная'], new Date(2026, 9, 2))
    expect(draft.intro).toBe('Я, Тестов Георгий Юрьевич, учитель информатики и математики, вынужден сообщить о неподобающем поведении учеников 7А класса.')
    expect(draft.pupils.map(row => row.reason)).toEqual(['', 'Исходная'])
    expect(memoText(draft, ['Первая', 'Исправлено'])).toBe(
        draft.intro + '\n10.09.2026, предмет «Математика».\nПримеров Иван — Первая\nПримерова Анна — Исправлено')
    expect(draft.date).toBe('02.10.2026')
    expect(draft.signature).toBe('Тестов Г. Ю.')
})
