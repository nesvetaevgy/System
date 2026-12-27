import { computeLessonYokes, pointTone } from './lessonYokes'
import { defaultTemplate, memoDraft, studentReference } from './memoDraft'
import { Lesson, Student } from '../../types'

const student: Student = { pk: 1, fields: {
    firstname: 'Иван', lastname: 'Примеров', patronymic: 'Иванович', class_pk: 1, subjects_pk: [1],
} }

test('цвет общей суммы баллов на всех границах', () => {
    expect([-3, -2, -1, 0, 1, 2, 3].map(pointTone))
        .toEqual(['red', 'red', 'yellow', 'green', 'green', 'purple', 'purple'])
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

test('родительный падеж, нейтральная форма и реквизиты черновика', () => {
    const draft = memoDraft({ ...defaultTemplate, teacher: 'Тестов Георгий Юрьевич', signature: 'Тестов Г. Ю.', school: 'Школа' }, [student],
        '7А', 'Математика', new Date('2026-09-10'), ['Наблюдение 1.', 'Наблюдение 2.'], new Date(2026, 9, 2))
    expect(draft.body).toContain('ученика Примерова Ивана')
    expect(draft.body).toContain('10.09.2026, 7А класс')
    expect(draft.reason).toBe('Наблюдение 1.\nНаблюдение 2.')
    expect(draft.date).toBe('02.10.2026')
    expect(draft.signature).toBe('Тестов Г. Ю.')
    expect(studentReference({ pk: 2, fields: { ...student.fields,
        firstname: 'Анна', lastname: 'Примерова', patronymic: 'Ивановна' } }))
        .toBe('ученицы Примеровой Анны')
    expect(studentReference({ pk: 3, fields: { ...student.fields, patronymic: '' } }))
        .toBe('ученика Примерова Ивана')
    expect(studentReference({ pk: 4, fields: { ...student.fields, lastname: 'Ким', patronymic: '' } }))
        .toBe('ФИО: Ким Иван')
})

test('несколько учеников в одной докладной и пустая причина', () => {
    const second = { pk: 2, fields: { ...student.fields, lastname: 'Примерова', firstname: 'Анна', patronymic: 'Ивановна' } }
    const result = memoDraft({ ...defaultTemplate, school: 'Учебная школа' }, [student, second], '6А', 'Информатика', new Date('2026-09-10'), [])
    expect(result.body).toContain('ученика Примерова Ивана и ученицы Примеровой Анны')
    expect(result.body).not.toContain('Иванович')
    expect(result.body).not.toContain('Ивановна')
    expect(result.reason).toBe('')
    expect(result.school).toBe('Учебная школа')
})
